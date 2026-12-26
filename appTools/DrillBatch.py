"""Independent Excellon drilling programs for manual bit changes."""
import logging
import shutil
import tempfile
import math
import re
from copy import copy, deepcopy
from pathlib import Path
from types import SimpleNamespace

from PyQt5 import QtCore, QtWidgets as W
from camlib import CNCjob, AttrDict


class DrillProgram(CNCjob):
    def __init__(self, app, units, pp):
        # Geometry normally registers a temporary drawing layer in its constructor.
        # This job runs off-screen and must not touch either canvas from the worker.
        self.app = SimpleNamespace(defaults=app.defaults, decimals=app.decimals,
                                   preprocessors=app.preprocessors, is_legacy=False,
                                   plotcanvas=SimpleNamespace(new_shape_collection=lambda layers: None))
        super().__init__(units=units, kind='cncjob', pp_excellon_name=pp)
        self.app = app
        self.coords_decimals = int(app.defaults['cncjob_coords_decimals'])
        self.fr_decimals = int(app.defaults['cncjob_fr_decimals'])
        self.use_ui = True
        self.origin_kind = self.toolchange_xy_type = 'excellon'
        # camlib always invokes toolchange_code, even for a single drill.
        # Lift first without modifying the preprocessor shared by other jobs.
        self.pp_excellon = copy(self.pp_excellon)
        self.pp_excellon.toolchange_code = self.pp_excellon.lift_code

    def doformat2(self, fun, **kwargs):
        # A failed preprocessor must not result in a partial machine program.
        params = AttrDict()
        params.update(self.postdata)
        params.update(kwargs)
        return fun(params)

    def optimized_travelling_salesman(self, points, start=None):
        # The legacy heuristic also drills its initial point a second time.
        first = points.pop(0)
        return super().optimized_travelling_salesman(points, start=first)

    def render(self, uid, tool, nominal):
        points = tool['drills']
        dia = tool['tooldia']
        data = tool['data']
        if not points or not math.isfinite(dia) or dia <= 0:
            raise ValueError('Confira o diâmetro e os pontos de furação.')
        for key in ('travelz', 'feedrate_z', 'endz'):
            if not math.isfinite(float(data['tools_drill_' + key])) or float(data['tools_drill_' + key]) <= 0:
                raise ValueError('Confira Z de deslocamento, Z final e avanço Z.')
        if data['tools_drill_multidepth'] and not float(data['tools_drill_depthperpass']) > 0:
            raise ValueError('A profundidade por passe deve ser positiva.')
        if data['tools_drill_cutz'] >= 0 or data['tools_drill_cutz'] - data['tools_drill_offset'] >= 0:
            raise ValueError('Confira a profundidade e o offset Z da broca.')
        self.options = dict(type='Excellon', ppname_e=self.pp_excellon_name,
                            xmin=min(p.x for p in points), ymin=min(p.y for p in points),
                            xmax=max(p.x for p in points), ymax=max(p.y for p in points),
                            Tools_in_use=[['Tool', 'Diameter', 'Drills', 'Slots'],
                                          [str(uid), str(dia), str(len(points)), '0']])
        self.exc_cnc_tools = {dia: dict(tool=uid, data=data, nr_drills=len(points), nr_slots=0)}
        self.oldx = self.oldy = 0.0
        opt = self.app.defaults['excellon_optimization_type']
        if len(points) < 3 or opt not in ('M', 'B', 'T'):
            opt = 'T'
        result = self.excellon_tool_gcode_gen(uid, points, {uid: tool}, first_pt=(0, 0),
                                             is_first=True, is_last=True, opt_type=opt, toolchange=False)
        if result == 'fail':
            raise ValueError('Falha na geração da ferramenta T%s.' % uid)
        body, _, start = result
        header = '(Excellon %s %s | Broca %s %s | Furos %d)' % (
            nominal, self.units, dia, self.units, len(points))
        parts = [header, start, self.app.defaults['cncjob_prepend'], body, self.app.defaults['cncjob_append']]
        code = '\n'.join(part.strip() for part in parts if part and part.strip()) + '\n'
        commands = re.sub(r'\([^)]*\)|;[^\n]*', '', code)
        if re.search(r'M0*6(?![0-9])', commands, re.I):
            raise ValueError('Há um M6 no programa. Confira o preâmbulo e o pós-processador.')
        if not start.strip() or not body.strip():
            raise ValueError('Programa incompleto.')
        self.gc_start = header + '\n' + start
        self.gcode = body
        return code

    def add_to_project(self, name, code):
        """Use the regular CNC job creation path after the entire batch is on disk."""
        def initialize(job, app):
            dia = self.tooldia
            entry = self.exc_cnc_tools[dia]
            data = dict(entry['data'], tools_drill_ppname_e=self.pp_excellon_name)
            job.options.update(self.options)
            job.options['plot'] = False
            job.options['tooldia'] = dia
            job.origin_kind = job.toolchange_xy_type = 'excellon'
            job.multitool = job.use_ui = True
            job.pp_excellon_name = self.pp_excellon_name
            job.pp_excellon = app.preprocessors[self.pp_excellon_name]
            job.coords_decimals, job.fr_decimals = self.coords_decimals, self.fr_decimals
            job.tooldia, job.tool = dia, self.tool
            job.z_cut, job.z_move = self.z_cut, self.z_move
            job.z_feedrate, job.spindlespeed = self.z_feedrate, self.spindlespeed
            job.gc_start, job.gcode, job.source_file = self.gc_start, self.gcode, code
            parsed = job.excellon_tool_gcode_parse(dia, gcode=code, start_pt=(0, 0))
            if not parsed or parsed == 'fail':
                return 'fail'
            job.gcode_parsed = parsed
            job.create_geometry()
            drills = self.exc_tools[entry['tool']]['drills']
            job.exc_cnc_tools = {dia: dict(entry, data=data, offset=-float(data['tools_drill_offset']),
                                           gcode=self.gcode, gcode_parsed=parsed,
                                           solid_geometry=[pt.buffer(dia / 2) for pt in drills])}
            job.travel_distance = self.measured_distance

        return self.app.app_obj.new_object('cncjob', name, initialize, plot=False, autoselected=False)


def diameter(value):
    whole, fraction = ('%.8f' % value).split('.')
    return whole + '.' + fraction.rstrip('0').ljust(2, '0')


def output_name(name, nominal, actual, units):
    stem = re.sub(r'(?i)\.(drl|exc|xln|txt)$', '', Path(name).name)
    stem = re.sub(r'[<>:"/\\|?*]', '_', stem)
    if nominal is None:
        return stem + '_broca_' + diameter(actual) + units.lower() + '.nc'
    suffix = diameter(nominal) + units.lower()
    if not math.isclose(nominal, actual, abs_tol=1e-9):
        suffix += '_broca_' + diameter(actual) + units.lower()
    return stem + '_' + suffix + '.nc'


def confirm_overwrite(parent, folder, names):
    existing = [name for name in names if (Path(folder) / name).exists()]
    if not existing:
        return existing
    dialog = W.QDialog(parent)
    dialog.setWindowTitle('Confirmar regravação')
    layout = W.QVBoxLayout(dialog)
    label = W.QLabel()
    label.setTextFormat(QtCore.Qt.PlainText)
    label.setWordWrap(True)
    label.setText('Se continuar, o FlatCAM vai regravar os seguintes arquivos em %s:' % folder)
    layout.addWidget(label)
    files = W.QListWidget()
    files.addItems(existing)
    files.setSelectionMode(W.QAbstractItemView.NoSelection)
    layout.addWidget(files)
    buttons = W.QDialogButtonBox()
    overwrite = buttons.addButton('Regravar e continuar', W.QDialogButtonBox.AcceptRole)
    overwrite.setAutoDefault(False)
    cancel = buttons.addButton('Cancelar', W.QDialogButtonBox.RejectRole)
    cancel.setDefault(True)
    cancel.setFocus()
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    layout.addWidget(buttons)
    dialog.resize(550, min(500, 160 + len(existing) * 24))
    return existing if dialog.exec_() == W.QDialog.Accepted else None


def save_programs(folder, programs, overwrite=()):
    # Prepare replacements and backups before touching any existing program.
    folder = Path(folder)
    with tempfile.TemporaryDirectory(dir=folder, prefix='.flatcam-') as tmp:
        stage = Path(tmp)
        backups = stage / 'originals'
        backups.mkdir()
        for name, code in programs.items():
            with (stage / name).open('x', encoding='utf-8', newline='\n') as stream:
                stream.write(code)
            if name in overwrite:
                shutil.copy2(folder / name, backups / name)
        written = []
        try:
            for name in programs:
                path = folder / name
                if name in overwrite:
                    (stage / name).replace(path)
                    written.append(name)
                else:
                    # A new file appearing after confirmation must not be overwritten.
                    with path.open('xb') as out:
                        written.append(name)
                        with (stage / name).open('rb') as src:
                            shutil.copyfileobj(src, out)
        except Exception:
            for name in reversed(written):
                if name in overwrite:
                    (backups / name).replace(folder / name)
                else:
                    (folder / name).unlink(missing_ok=True)
            raise


def choose_tools(parent, tools, selected, units, pp):
    dialog = W.QDialog(parent)
    dialog.setWindowTitle('Furação por diâmetro')
    layout = W.QVBoxLayout(dialog)
    layout.addWidget(W.QLabel('Um arquivo .nc por broca real. Mesma origem XY, sem M6.'))
    layout.addWidget(W.QLabel('Unidade: %s    •    Pós-processador: %s' % (units, pp)))
    table = W.QTableWidget(len(tools), 5, dialog)
    table.setHorizontalHeaderLabels(['Gerar', 'Excellon', 'Furos', 'Rasgos', 'Broca real'])
    table.verticalHeader().hide()
    table.setEditTriggers(W.QAbstractItemView.NoEditTriggers)
    table.horizontalHeader().setSectionResizeMode(W.QHeaderView.Stretch)
    rows = []
    for row, (uid, nominal) in enumerate(tools):
        check = W.QTableWidgetItem('T%s' % uid)
        check.setFlags(QtCore.Qt.ItemIsEnabled | QtCore.Qt.ItemIsUserCheckable)
        check.setCheckState(QtCore.Qt.Checked if uid in selected else QtCore.Qt.Unchecked)
        table.setItem(row, 0, check)
        tool = parent.excellon_tools[uid]
        for column, text in enumerate((diameter(nominal), len(tool.get('drills', [])),
                                      len(tool.get('slots', []))), 1):
            table.setItem(row, column, W.QTableWidgetItem(str(text)))
        bit = W.QDoubleSpinBox()
        bit.setDecimals(max(3, int(parent.app.decimals)))
        bit.setRange(10 ** -bit.decimals(), 9999)
        bit.setSingleStep(0.05 if units == 'MM' else 0.001)
        bit.setValue(nominal)
        table.setCellWidget(row, 4, bit)
        rows.append((uid, check, bit))
    layout.addWidget(table)
    note = W.QLabel('Informe a mesma broca real para reunir os furos no mesmo arquivo. '
                    'O Excellon original é preservado. '
                    'Rasgos só entram se a conversão em furos estiver ativada.')
    note.setWordWrap(True)
    layout.addWidget(note)
    buttons = W.QDialogButtonBox(W.QDialogButtonBox.Ok | W.QDialogButtonBox.Cancel)
    buttons.button(W.QDialogButtonBox.Ok).setText('Escolher pasta…')
    buttons.button(W.QDialogButtonBox.Cancel).setText('Cancelar')

    def selected_bits():
        # Repeated spin-box steps can leave a binary rounding error (e.g. 0.9999999999999998).
        # Use the displayed diameter for both the file count and the export.
        return {uid: round(bit.value(), bit.decimals()) for uid, check, bit in rows
                if check.checkState() == QtCore.Qt.Checked}

    def update_count():
        count = len(set(selected_bits().values()))
        save = buttons.button(W.QDialogButtonBox.Ok)
        save.setEnabled(count > 0)
        save.setText('Salvar %d arquivo(s) .nc…' % count)

    table.itemChanged.connect(update_count)
    for _, _, bit in rows:
        bit.valueChanged.connect(update_count)
    update_count()
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    layout.addWidget(buttons)
    dialog.resize(590, min(620, 210 + 32 * len(rows)))
    if dialog.exec_() != W.QDialog.Accepted:
        return {}
    return selected_bits()


def build_plans(parent, name, bits, points, units):
    """Collect selected drill locations by physical bit, preserving the source tools."""
    groups = {}
    for uid, actual in bits.items():
        original = parent.excellon_tools[uid]
        if not points.get(uid):
            raise ValueError('T%s sem furos. Desmarque a ferramenta ou converta os rasgos.' % uid)
        for area in parent.app.exc_areas.exclusion_areas_storage:
            if any(pt.buffer(actual / 2).intersects(area['shape']) for pt in points[uid]):
                raise ValueError('T%s intercepta uma área de exclusão.' % uid)

        data = deepcopy(original['data'])
        data['tools_drill_toolchange'] = False
        data.setdefault('tools_drill_offset', 0.0)
        if actual not in groups:
            item = dict(tooldia=actual, drills=[], slots=[], data=data)
            groups[actual] = uid, item, []
        first_uid, item, diameters = groups[actual]
        # A single drilling program uses one set of machining parameters.
        for key in ('cutz', 'offset', 'travelz', 'feedrate_z', 'feedrate_rapid', 'spindlespeed',
                    'spindledir', 'multidepth', 'depthperpass', 'dwell', 'dwelltime', 'f_retract',
                    'f_plunge', 'startz', 'endz', 'endxy'):
            field = 'tools_drill_' + key
            if data.get(field) != item['data'].get(field):
                raise ValueError('T%s e T%s usam a mesma broca, mas têm configurações diferentes (%s). '
                                 'Iguale os parâmetros de furação antes de exportar.' % (first_uid, uid, key))
        item['drills'].extend(points[uid])
        diameters.append(float(original['tooldia']))

    plans = {}
    for actual, (uid, item, diameters) in groups.items():
        nominal = diameters[0] if len(diameters) == 1 else None
        filename = output_name(name, nominal, actual, units)
        if filename in plans:
            filename = filename[:-3] + '_T%s.nc' % uid
        plans[filename] = uid, item, ', '.join(diameter(value) for value in diameters)
    return plans


def export_batch(parent, obj, sorted_tools):
    app = parent.app
    units = parent.units.upper()
    pp = parent.t_ui.pp_excellon_name_cb.get_value()
    selected = [uid for uid, _ in sorted_tools]
    bits = choose_tools(parent, sorted_tools, selected, units, pp)
    if not bits:
        return
    try:
        if 'laser' in pp.lower():
            raise ValueError('Selecione um pós-processador de furação.')
        for uid in bits:
            tool = parent.excellon_tools[uid]
            if tool.get('slots') and tool['data']['tools_drill_drill_slots']:
                if parent.t_ui.drill_overlap_entry.get_value() >= 100:
                    raise ValueError('Sobreposição de rasgos deve ser inferior a 100%.')
        points = parent.create_drill_points(list(bits), list(bits.items()))
        plans = build_plans(parent, obj.options['name'], bits, points, units)
        folder = W.QFileDialog.getExistingDirectory(parent, 'Salvar arquivos de furação', app.get_last_save_folder() or '')
        if not folder:
            return
        overwrite = confirm_overwrite(parent, folder, plans)
        if overwrite is None:
            return
    except Exception as error:
        W.QMessageBox.warning(parent, 'Furação por diâmetro', str(error))
        return

    def generate():
        try:
            with app.proc_container.new('Gerando furação por diâmetro…'):
                programs, jobs = {}, {}
                for name, (uid, item, nominal) in plans.items():
                    jobs[name] = DrillProgram(app, units, pp)
                    programs[name] = jobs[name].render(uid, item, nominal)
                save_programs(folder, programs, overwrite)
            summary = '%d arquivo(s) gravados em %s' % (len(programs), folder)
            failed = []
            for name, job in jobs.items():
                try:
                    if job.add_to_project(name, programs[name]) == 'fail':
                        failed.append(name)
                except Exception:
                    logging.getLogger('base').exception('Could not add CNC Job %s', name)
                    failed.append(name)
            summary += '\nCNC Job: %d de %d' % (len(programs) - len(failed), len(programs))
            app.inform.emit(('[WARNING_NOTCL] ' if failed else '[success] ') + summary)
            text = summary + '\n\n' + '\n'.join(programs)
            if failed:
                text += '\n\nSalvos em disco, mas ausentes do projeto:\n' + '\n'.join(failed)
            parent.batch_finished.emit(not failed, text)
        except Exception as error:
            logging.getLogger('base').exception('Drilling batch failed')
            app.inform.emit('[ERROR_NOTCL] Falha na furação por diâmetro: %s' % error)

            parent.batch_finished.emit(False, str(error))

    parent.t_ui.batch_button.setEnabled(False)
    app.worker_task.emit({'fcn': generate, 'params': []})
