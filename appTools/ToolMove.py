# ##########################################################
# FlatCAM: 2D Post-processing for Manufacturing            #
# File Author: Marius Adrian Stanciu (c)                   #
# Date: 3/10/2019                                          #
# MIT Licence                                              #
# ##########################################################

from PyQt5 import QtWidgets, QtCore, QtGui
from appTool import AppTool
from appGUI.VisPyVisuals import *

from collections import deque
from weakref import ref
from math import isfinite, isclose
import logging
import gettext
import appTranslation as fcTranslate
import builtins

fcTranslate.apply_language('strings')
if '_' not in builtins.__dict__:
    _ = gettext.gettext

log = logging.getLogger('base')


class MovePreview(QtWidgets.QWidget):
    """Draw a translucent copy without modifying the source geometry."""
    def __init__(self, canvas, objects):
        super().__init__(canvas)
        self.setAttribute(QtCore.Qt.WA_TransparentForMouseEvents)
        self.setAttribute(QtCore.Qt.WA_NoSystemBackground)
        self.setGeometry(canvas.rect())
        self.path = QtGui.QPainterPath()
        for obj in objects:
            self.add_geometry(getattr(obj, 'solid_geometry', None))
        self.transform = QtGui.QTransform()

    def add_geometry(self, geo):
        if isinstance(geo, (tuple, list)):
            for part in geo:
                self.add_geometry(part)
        elif geo is None or getattr(geo, 'is_empty', True):
            return
        elif geo.geom_type == 'Polygon':
            self.add_geometry(geo.exterior)
            for ring in geo.interiors:
                self.add_geometry(ring)
        elif hasattr(geo, 'geoms'):
            for part in geo.geoms:
                self.add_geometry(part)
        else:
            points = iter(geo.coords)
            self.path.moveTo(*next(points)[:2])
            for point in points:
                self.path.lineTo(*point[:2])

    def paintEvent(self, event):
        painter = QtGui.QPainter(self)
        painter.setTransform(self.transform)
        painter.setPen(QtGui.QPen(QtGui.QColor('#009BCD'), 0))
        painter.drawPath(self.path)
        painter.end()


class ToolMove(AppTool):

    toolName = _("Move")
    history_changed = QtCore.pyqtSignal()
    replot_signal = QtCore.pyqtSignal(list)

    def __init__(self, app):
        self.history = deque(maxlen=50)
        self.redo_history = deque(maxlen=50)
        self.busy = False
        self.single_target = None
        AppTool.__init__(self, app)
        self.app = app
        self._move_canvas = None
        self._previous_cursor = None
        self.decimals = self.app.decimals

        self.layout.setContentsMargins(0, 0, 3, 0)
        self.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Maximum)

        self.point1 = None

        # the default state is disabled for the Move command
        self.setVisible(False)

        # VisPy visuals
        if self.app.is_legacy is False:
            self.sel_shapes = ShapeCollection(parent=self.app.plotcanvas.view.scene, layers=1)
        else:
            from appGUI.PlotCanvasLegacy import ShapeCollectionLegacy
            self.sel_shapes = ShapeCollectionLegacy(obj=self, app=self.app, name="move")

        self.replot_signal[list].connect(self.replot)
        self.history_changed.connect(self.refresh_history_actions)
        self.refresh_history_actions()

    def refresh_history_actions(self):
        available = not self.busy and self._move_canvas is None
        self.app.ui.undo_move_action.setEnabled(available and bool(self.history))
        self.app.ui.redo_move_action.setEnabled(available and bool(self.redo_history))

    def install(self, icon=None, separator=None, **kwargs):
        AppTool.install(self, icon, separator, shortcut='M', **kwargs)

    def _move_objects(self):
        if self.single_target is None:
            return self.app.collection.get_selected()
        return [obj for obj in self.app.collection.get_list() if obj is self.single_target]

    def run(self, toggle, target=None):
        self.app.defaults.report_usage("ToolMove()")

        if self.busy:
            self.app.inform.emit(_("Aguarde o movimento terminar."))
            return
        if self.app.tool_tab_locked is True:
            return
        self.single_target = target
        self.toggle()

    def toggle(self, toggle=False):
        if self._move_canvas is not None:
            canvas = self._move_canvas
            canvas.removeEventFilter(self)
            if self._previous_cursor is None:
                canvas.unsetCursor()
            else:
                canvas.setCursor(self._previous_cursor)
            self.preview.hide()
            self.preview.deleteLater()
            self.preview = self._move_canvas = self._previous_cursor = None
            self.point1 = self.single_target = None
            self.targets = []
            self.app.command_active = None
            self.history_changed.emit()
            self.setVisible(False)
            return
        if self.busy or self.app.command_active:
            return
        self.targets = [o for o in self._move_objects() if o.options['plot'] and o.visible]
        if not self.targets:
            self.app.inform.emit(_("[WARNING_NOTCL] Selecione um objeto visível."))
            return
        canvas = self.app.plotcanvas.native
        self.preview = MovePreview(canvas, self.targets)
        self.app.delete_selection_shape()
        self.app.selection_type = None
        self.app.command_active = "Move"
        self.setVisible(True)
        self._move_canvas = canvas
        self.history_changed.emit()
        self.point1 = None
        self.dragged = False
        self.second_press = False
        if canvas.testAttribute(QtCore.Qt.WA_SetCursor):
            self._previous_cursor = canvas.cursor()
        canvas.setCursor(QtCore.Qt.SizeAllCursor)
        canvas.installEventFilter(self)
        canvas.setFocus()
        self.app.inform.emit(_("Arraste o desenho ou clique na origem e no destino. Esc cancela."))

    def _world(self, x, y):
        plot = self.app.plotcanvas
        if self.app.is_legacy:
            scale = plot.figure.bbox.height / max(1, self._move_canvas.height())
            return plot.axes.transData.inverted().transform((x * scale, plot.figure.bbox.height - y * scale))
        return plot.translate_coords((x, y))[:2]

    def _preview_at(self, dx, dy):
        # Derive the pixel transform from the current zoom and pan.
        canvas = self._move_canvas
        w, h = max(1, canvas.width()), max(1, canvas.height())
        x0, y0 = self._world(0, 0)
        x1, y1 = self._world(w, h)
        if x1 == x0 or y1 == y0:
            return
        sx, sy = w / (x1 - x0), h / (y1 - y0)
        self.preview.transform = QtGui.QTransform(sx, 0, 0, sy, (dx - x0) * sx, (dy - y0) * sy)
        self.preview.setGeometry(canvas.rect())
        self.preview.show()
        self.preview.update()

    def eventFilter(self, watched, event):
        if watched is not getattr(self, '_move_canvas', None):
            return super().eventFilter(watched, event)
        kind = event.type()
        if kind == QtCore.QEvent.KeyPress and event.key() == QtCore.Qt.Key_Escape:
            self.toggle()
            self.app.inform.emit(_("Cancelled."))
            return True
        press = kind in (QtCore.QEvent.MouseButtonPress, QtCore.QEvent.MouseButtonDblClick)
        release = kind == QtCore.QEvent.MouseButtonRelease
        if not (press or release or kind == QtCore.QEvent.MouseMove):
            return False
        if (press or release) and event.button() != QtCore.Qt.LeftButton:
            return False
        if not press and self.point1 is None:
            return release
        if kind == QtCore.QEvent.MouseMove and event.buttons() & (QtCore.Qt.RightButton | QtCore.Qt.MiddleButton):
            return False
        pos = self._world(event.x(), event.y())
        if self.app.grid_status():
            pos = self.app.geo_editor.snap(*pos)
        if press:
            self.second_press = self.point1 is not None
            if not self.second_press:
                self.point1 = pos
                self.start_pixel = event.pos()
            return True
        dx, dy = pos[0] - self.point1[0], pos[1] - self.point1[1]
        if release or event.buttons() & QtCore.Qt.LeftButton:
            self.dragged |= (event.pos() - self.start_pixel).manhattanLength() >= 3
        if release:
            if self.dragged or self.second_press:
                targets = self.targets
                self.toggle()
                if all(obj in self.app.collection.get_list() for obj in targets):
                    self.translate_objects(targets, (dx, dy))
            else:
                self.app.inform.emit(_("Clique no destino."))
            return True
        self._preview_at(dx, dy)
        return True

    @staticmethod
    def capture_gerbers(objects):
        # The normal delete path disposes of the UI and options. Keep project
        # data only, without the option callbacks or a reference to the widget.
        saved = []
        for obj in objects:
            state = obj.to_dict()
            state['options'] = dict(obj.options)
            saved.append((ref(obj), state))
        return {'gerbers': saved}

    def _replay_delete(self, stack, redo):
        collection = self.app.collection
        entries = stack[-1]['gerbers']
        if redo:
            targets = [link() for link, state in entries]
            if any(obj is None or obj not in collection.get_list() for obj in targets):
                self.app.inform.emit(_("[WARNING_NOTCL] Gerber indisponível para refazer a exclusão."))
                return
            deletion = self.capture_gerbers(targets)
            collection.set_all_inactive()
            for obj in targets:
                collection.set_active(obj.options['name'])
            if set(map(id, collection.get_selected())) != set(map(id, targets)):
                self.app.inform.emit(_("[WARNING_NOTCL] Seleção alterada. Exclusão cancelada."))
                return
            self.app.on_delete(force_deletion=True)
            stack.pop()
            self.history.append(deletion)
        else:
            restored = []
            for old, state in entries:
                name = state['options']['name']

                def initialize(obj, app, data=state):
                    obj.from_dict(data)

                obj = self.app.app_obj.new_object('gerber', name, initialize, plot=False, autoselected=False)
                if obj is None or obj == 'fail':
                    self.app.inform.emit('[ERROR_NOTCL] Falha ao restaurar ' + name)
                    break
                obj.fill_color = state['fill_color']
                obj.outline_color = state['outline_color']
                # Preserve earlier movement and mirror history across recreation.
                for entry in self.history:
                    if isinstance(entry, dict):
                        continue
                    records = entry[0]
                    for i, (link, bounds) in enumerate(records):
                        if link is old:
                            records[i] = (ref(obj), bounds)
                restored.append((ref(obj), None))
                if obj.options['plot']:
                    self.replot_signal.emit([obj])
            if not restored:
                return
            if len(restored) == len(entries):
                stack.pop()
            else:
                del entries[:len(restored)]
            self.redo_history.append({'gerbers': restored})
            self.app.inform.emit('[success] Gerbers restaurados: %d' % len(restored))
        self.history_changed.emit()

    def undo_move(self):
        self._replay_move(redo=False)

    def redo_move(self):
        self._replay_move(redo=True)

    def _replay_move(self, redo):
        if self.app.call_source != 'app':
            return
        if self.busy or self.app.command_active:
            self.app.inform.emit(_("Conclua ou cancele a operação atual primeiro."))
            return
        stack = self.redo_history if redo else self.history
        if not stack:
            self.app.inform.emit(_("Nada para refazer.") if redo else _("Nada para desfazer."))
            return
        if isinstance(stack[-1], dict):
            self._replay_delete(stack, redo)
            return
        records, vector, axis = stack[-1]
        current = self.app.collection.get_list()
        objects = []
        for weak_obj, bounds in records:
            obj = weak_obj()
            if obj is None or obj not in current or not all(
                    isclose(a, b, rel_tol=1e-10, abs_tol=1e-8) for a, b in zip(bounds, obj.bounds())):
                self.reset_history()
                self.app.inform.emit(_("[WARNING_NOTCL] Objeto alterado ou removido. Histórico de movimentos limpo."))
                return
            objects.append(obj)
        # A reflection is its own inverse and must reuse its original center.
        value = vector if redo or axis else (-vector[0], -vector[1])
        self.translate_objects(objects, value, redo=redo, undo=not redo, mirror_axis=axis)

    def mirror_objects(self, targets, reference, coordinate):
        if self.app.call_source != 'app' or self.app.command_active or self.app.tool_tab_locked:
            return
        current = self.app.collection.get_list()
        if not targets or any(obj not in current or obj.kind not in ('gerber', 'excellon')
                              or not obj.options['plot'] or not obj.visible for obj in [reference] + targets):
            return
        xmin, ymin, xmax, ymax = reference.bounds()
        center = ((xmin + xmax) / 2, (ymin + ymax) / 2)
        # Transform's Flip X changes X by reflecting across the vertical axis.
        self.translate_objects(targets, center, mirror_axis={'X': 'Y', 'Y': 'X'}[coordinate])

    def translate_objects(self, objects, vector, undo=False, redo=False, mirror_axis=None):
        if self.busy:
            self.app.inform.emit(_("Aguarde o movimento terminar."))
            return
        try:
            dx, dy = map(float, vector)
            if not (isfinite(dx) and isfinite(dy)):
                raise ValueError
        except (ValueError, TypeError):
            self.app.inform.emit(_("[ERROR_NOTCL] Deslocamento inválido."))
            return
        if not objects or (not mirror_axis and dx == 0 and dy == 0):
            return
        for obj in objects:
            if obj.kind == 'gerber' and getattr(obj, 'ui', None):
                obj.ui.aperture_table_visibility_cb.setChecked(False)
        self.busy = True
        self.history_changed.emit()
        history, future = self.history, self.redo_history

        def apply_transform(obj, reverse=False):
            if not mirror_axis:
                return obj.offset((-dx, -dy) if reverse else (dx, dy))
            result = obj.mirror(mirror_axis, (dx, dy))
            if result != 'fail':
                key = 'mirror_x' if mirror_axis == 'Y' else 'mirror_y'
                obj.options[key] = not obj.options.get(key, False)
            return result

        def worker():
            moved = []
            records = []
            try:
                with self.app.proc_container.new(_("Espelhando…") if mirror_axis else _("Moving ...")):
                    for obj in objects:
                        source = getattr(obj, 'source_file', None)
                        if apply_transform(obj) == 'fail':
                            raise RuntimeError("offset failed")
                        moved.append((obj, source))
                        bounds = tuple(obj.bounds())
                        records.append((ref(obj), bounds))
                        if obj.kind in ('gerber', 'excellon'):
                            export = getattr(self.app.f_handlers, 'export_' + obj.kind)
                            data = export(obj_name=obj.options['name'], filename=None, local_use=obj, use_thread=False)
                            if data in (None, 'fail'):
                                raise RuntimeError("export failed")
                            obj.source_file = data
                    if undo:
                        history.pop()
                        future.append((records, (dx, dy) if mirror_axis else (-dx, -dy), mirror_axis))
                    else:
                        if redo:
                            future.pop()
                        else:
                            future.clear()
                        history.append((records, (dx, dy), mirror_axis))
                self.app.inform.emit(_("[success] Movimento desfeito.") if undo else
                                     _("[success] Movimento refeito.") if redo else
                                     _("[success] Espelhamento concluído.") if mirror_axis else
                                     _("[success] Movimento concluído."))
            except Exception:
                log.exception("Movement failed")
                for obj, source in reversed(moved):
                    try:
                        if apply_transform(obj, reverse=True) == 'fail':
                            raise RuntimeError("rollback failed")
                        obj.source_file = source
                    except Exception:
                        history.clear()
                        future.clear()
                        log.exception("Movement rollback failed")
                self.app.inform.emit(_("[ERROR_NOTCL] Falha ao mover. Confira as posições."))
            finally:
                self.busy = False
                self.history_changed.emit()
                if self.history is history:
                    for obj in objects:
                        self.app.app_obj.object_changed.emit(obj)
                    self.replot_signal.emit(objects)

        self.app.worker_task.emit({'fcn': worker, 'params': []})

    def reset_history(self):
        if self._move_canvas is not None:
            self.toggle()
        self.history = deque(maxlen=50)
        self.redo_history = deque(maxlen=50)
        self.history_changed.emit()

    def replot(self, obj_list):

        def worker_task():
            with self.app.proc_container.new('%s ...' % _("Plotting")):
                for sel_obj in obj_list:
                    sel_obj.plot()

        self.app.worker_task.emit({'fcn': worker_task, 'params': []})
