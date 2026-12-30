# FlatCAM 9.0 Beta — mudanças desta versão

**Melhorias desenvolvidas por Joarez Brigina com a ajuda do Codex, a IA de programação da OpenAI.**

## Mover o desenho com o mouse

Selecione o objeto e acione a ferramenta de movimento. **Arraste o desenho até a nova posição** ou clique na origem e depois no destino. O menu **Mover somente** permite escolher um objeto individual. Pressione **Esc** para cancelar.

## Inverter X ou Y para alinhar a dupla face

No menu **Espelhar Gerber / Excellon**, escolha o objeto e a direção da inversão.

- **Inverter X ↔** troca a esquerda pela direita.
- **Inverter Y ↕** troca a parte de cima pela de baixo.
- Para manter os furos alinhados com o cobre, espelhe o Excellon pelo centro do Gerber ou selecione o Gerber e os Excellon e use **Com os Excellon selecionados**. O espelhamento preserva os parâmetros de usinagem das ferramentas Excellon.

**Ctrl+Z** e **Ctrl+Y** desfazem e refazem movimentos, espelhamentos e exclusões de objetos Gerber.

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

## Interface e inicialização

- Os ícones das barras de ferramentas ganharam cores para facilitar a identificação dos comandos.
- A inicialização e a abertura de arquivos Gerber evitam duplicar as conexões dos botões da barra de ferramentas.
- No Windows, **Abrir FlatCAM.bat** inicia o programa pelo ambiente Python local `.venv-flatcam`, quando já instalado.
