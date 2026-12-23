# Levantamento por drone com OpenDroneMap

Hoje a plataforma usa pegadas de satélite com **altura estimada**. Um voo autorizado troca a estimativa por medida. Nenhum levantamento foi importado até agora.

## Antes do voo
1. **Autorização escrita da empresa.** O sítio é uma instalação industrial de terceiro.
2. **Regras de voo.** Cadastro do drone na ANAC e autorização do espaço aéreo no DECEA (sistema SARPAS). Confira as regras em vigor na data do voo.
3. **Dados pessoais.** Fotos podem registrar pessoas e veículos: defina finalidade, guarda e descarte (LGPD).

## Passo a passo
1. **Planejar.** Gera `plano.json` e `linhas_de_voo.geojson` em `data/odm/voo1/`.
   ```bash
   python3 pipeline/s13_odm.py plano --projeto voo1 --gsd 3
   ```
   Para o sítio inteiro a 3 cm por pixel, o cálculo dá cerca de 1.800 fotos a 109 m de altura, e o ODM recomenda 128 GB de memória. Com `--gsd 5` são menos fotos, mas a altura passa de 120 m. A saída prática é voar por setores ou processar em outra máquina.
2. **Voar** e copiar as fotos para `data/odm/voo1/images/`. Pontos de controle em campo melhoram a precisão absoluta.
3. **Processar.** Exige Docker, que não está instalado neste computador.
   ```bash
   python3 pipeline/s13_odm.py processar --projeto voo1
   ```
   Sem Docker, o comando mostra o que rodar em outra máquina. Depois, copie a pasta do projeto de volta.
4. **Importar.** A data do voo é obrigatória. Sem `--aplicar-alturas`, ele só mostra a diferença entre o medido e o estimado.
   ```bash
   python3 pipeline/s13_odm.py importar --projeto voo1 --data-voo 2027-03-10 --aplicar-alturas
   ```
5. **Atualizar a cena** com as novas alturas.
   ```bash
   python3 pipeline/s12_tiles3d.py
   ```

O modelo aparece em **Sítio 3D → Modelos na cena**. Se ficar acima ou abaixo do terreno, importe de novo com `--desloc` (metros): a altitude do GPS do drone e a do SRTM usam referências diferentes.

## O que foi testado
A importação foi testada com superfícies sintéticas, fora do projeto: as 146 alturas simuladas foram recuperadas com erro de até 0,1 m. O processamento com fotos reais **não** foi testado.
