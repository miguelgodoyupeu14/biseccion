# Raíces con Bisección / Falsa Posición (Flask + SSE)

Enteros tratados como enteros. Decimales tratados como fracciones exactas (evita errores de punto flotante). 
Tabla de iteraciones en tiempo real mediante Server-Sent Events (SSE).

## Requisitos
- Python 3.9+ recomendado
- pip

## Instalación
```bash
pip install -r requirements.txt
```

## Ejecución
```bash
python app.py
```
Luego abre: <http://127.0.0.1:5000/>

## Uso
- Ingresa la función f(x) (ej: `x**3 - x - 2`). 
- Elige intervalo `[XL, XU]` (puedes usar enteros `1` o fracciones `1/2` o decimales `0.5`).
- Selecciona método: **Bisección** o **Falsa Posición**.
- Define el margen de error (%) y máximo de iteraciones.
- Observa la tabla que se va llenando fila a fila en tiempo real.

### Notas de precisión
- XL, XU y los cálculos del método se realizan con **Fraction** (exactos) cuando es posible.
- La evaluación de `f(x)` usa **SymPy** con alta precisión. Cuando produce decimales, estos se muestran también como **fracción exacta de su representación decimal**.
