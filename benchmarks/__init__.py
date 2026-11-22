"""
Paquete del benchmark (Fase 3 y 4 de la metodología del informe).

- medicion.py : cómo se mide (tiempo con perf_counter, memoria con tracemalloc),
                cómo se eligen los subgrafos y los datos de la máquina.
- graficos.py : gráficos PNG con matplotlib.
- correr.py   : experimentos y exportación de CSV.  Uso:  python -m benchmarks.correr [--rapido]

Los resultados (CSV, PNG y maquina.json) se guardan en esta misma carpeta y la
pestaña Benchmark del aplicativo los muestra.
"""
