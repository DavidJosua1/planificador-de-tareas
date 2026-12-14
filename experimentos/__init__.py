"""Experimentos de la fase 5. Cada módulo se ejecuta con `python -m`."""

import os

# NumPy y SciPy reservan memoria por cada hilo de OpenBLAS, cerca de 1 GB en 16
# núcleos. Aquí no hay álgebra lineal pesada, así que basta con uno. Va antes de
# importarlos; si la variable ya está definida, se respeta.
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
