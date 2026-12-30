# FlatCAM 9.0 Beta — mudanças desta versão

Esta versão adapta o fluxo de fabricação de placas de circuito impresso para quem usa o LightBurn na gravação e uma CNC com troca manual de brocas na furação.

## Filme positivo com furos para o LightBurn

- Na ferramenta **Film**, escolha o filme positivo e ative **Punch drill holes**. É possível usar um arquivo Excellon ou reunir os furos de todos os objetos Excellon do projeto.
- O SVG contém as aberturas dos furos na própria geometria do filme. Isso permite gravar as marcas de furação junto com o desenho da placa.
- O FlatCAM avisa quando os furos ficam fora do desenho ou quando a operação removeria toda a geometria.

## Furação com troca manual de brocas

- Em **Furação**, use **Exportar .nc por diâmetro…** para selecionar as ferramentas e informar o diâmetro real de cada broca. O FlatCAM grava um arquivo de G-code por diâmetro na pasta escolhida.
- Por exemplo, se os furos de 0,90 e 0,95 mm forem feitos com a mesma broca de 1,00 mm, informe 1,00 mm nas duas linhas. Os furos serão reunidos no mesmo arquivo. O Excellon original é preservado.
- A ferramenta avisa se os grupos que usam a mesma broca têm parâmetros de usinagem incompatíveis. Os rasgos entram na exportação quando a conversão em furos está ativada.
- A ferramenta de furação carrega automaticamente os parâmetros de Geometria, incluindo profundidade de corte, profundidade por passada, altura de deslocamento, Z inicial e final, posição final XY, avanço Z e rotação do spindle. Também usa o pré-processador de Geometria quando ele é compatível com a furação.
- A ordenação das ferramentas preserva os grupos de mesmo diâmetro e evita duplicar a contagem de furos.

## Posicionamento e alinhamento de placas dupla face

- Arraste o desenho ou clique na origem e no destino para mover objetos. **Esc** cancela a operação. O menu **Mover somente** permite escolher um objeto individual.
- Em **Espelhar Gerber / Excellon**, use **Inverter X** ou **Inverter Y**. É possível espelhar um Excellon pelo centro do Gerber ou espelhar o Gerber e os Excellon selecionados juntos, usando a mesma referência.
- O espelhamento preserva os parâmetros de usinagem das ferramentas Excellon.
- **Ctrl+Z** e **Ctrl+Y** desfazem e refazem movimentos, espelhamentos e exclusões de objetos Gerber.

## Interface e inicialização

- Os ícones das barras de ferramentas ganharam cores para facilitar a identificação dos comandos.
- A inicialização e a abertura de arquivos Gerber evitam duplicar as conexões dos botões da barra de ferramentas.
- No Windows, **Abrir FlatCAM.bat** inicia o programa pelo ambiente Python local `.venv-flatcam`, quando já instalado.
