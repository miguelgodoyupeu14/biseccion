# app.py
from flask import Flask, Response, request, render_template, stream_with_context
from fractions import Fraction
from decimal import Decimal, getcontext
import json
from sympy import symbols, sympify, Rational, N, lambdify
import plotly.graph_objects as go
import plotly.io as pio
import numpy as np
from flask_cors import CORS  
import re

app = Flask(__name__)
CORS(app)
# -------------------- Helpers --------------------
def parse_fraction(s: str) -> Fraction:
    s = s.strip()
    if "/" in s:
        num, den = s.split("/", 1)
        return Fraction(int(num.strip()), int(den.strip()))
    return Fraction(s)  # works for integer or decimal string

def sympy_to_decimal_str(val, digits: int = 50) -> str:
    try:
        return format(N(val, digits), 'f')
    except Exception:
        return str(val)

def eval_f(f_expr, x_sym, x_frac: Fraction, digits: int = 80):
    rat = Rational(x_frac.numerator, x_frac.denominator)
    val = f_expr.subs(x_sym, rat)
    return N(val, digits)

def sign_of(val) -> int:
    try:
        if val > 0:
            return 1
        if val < 0:
            return -1
        return 0
    except Exception:
        fv = float(val)
        return 1 if fv > 0 else (-1 if fv < 0 else 0)

def fraction_str(fr: Fraction) -> str:
    return f"{fr.numerator}/{fr.denominator}" if fr.denominator != 1 else f"{fr.numerator}"

def decimal_to_fraction_str(dec_str: str) -> str:
    fr = Fraction(dec_str)
    return fraction_str(fr)

# -------------------- Routes --------------------
@app.route("/")
def index():
    return render_template("index.html")

# SSE solver: bisection + false position streaming rows
@app.get("/solve")
def solve():
    func_str = request.args.get("func", "x**3 - x - 2")
    xl_str = request.args.get("xl", "1")
    xu_str = request.args.get("xu", "2")
    tol_percent_str = request.args.get("tol", "0.001")
    method = request.args.get("method", "biseccion").lower()
    max_iter = int(request.args.get("max_iter", "200"))
    digits = int(request.args.get("digits", "50"))

    # Decimal precision for error formatting
    getcontext().prec = max(60, digits + 20)

    x = symbols('x')
    try:
        func_str = func_str.replace("^", "**")
        func_str = re.sub(r"(\d)([a-zA-Z])", r"\1*\2", func_str)   # 400x -> 400*x
        func_str = re.sub(r"(\d)(\()", r"\1*\2", func_str)         # 400( -> 400*( 
        func_str = re.sub(r'(\))\s*(\()', r'\1*\2', func_str)      # )( -> )*(
        func_str = re.sub(r"(\d+\.\d+)\s*(\()", r"\1*\2", func_str) # 9.81( -> 9.81*(
        # Reemplazar constante e por exp(1)
        func_str = re.sub(r'(?<![a-zA-Z0-9_])e(?![a-zA-Z0-9_])', 'exp(1)', func_str)
        f_expr = sympify(func_str, locals={'x': x})
    except Exception as e:
        err = {"type": "error", "message": f"Error al interpretar f(x): {e}"}
        return Response(f"data: {json.dumps(err)}\n\n", mimetype="text/event-stream")

    try:
        xl = parse_fraction(xl_str)
        xu = parse_fraction(xu_str)
        tol_percent = Decimal(tol_percent_str)
    except Exception as e:
        err = {"type": "error", "message": f"Error en parámetros numéricos: {e}"}
        return Response(f"data: {json.dumps(err)}\n\n", mimetype="text/event-stream")

    # initial eval
    try:
        fxl = eval_f(f_expr, x, xl, digits + 20)
        fxu = eval_f(f_expr, x, xu, digits + 20)
        if sign_of(fxl) * sign_of(fxu) > 0:
            warn = {"type": "error", "message": "El intervalo inicial no encierra raíz (f(XL) y f(XU) tienen el mismo signo)."}
            return Response(f"data: {json.dumps(warn)}\n\n", mimetype="text/event-stream")
    except Exception as e:
        err = {"type": "error", "message": f"No se pudo evaluar f(x) en los extremos: {e}"}
        return Response(f"data: {json.dumps(err)}\n\n", mimetype="text/event-stream")

    def generate():
        iter_count = 0
        xr_old = None
        error_percent = Decimal("100")
        quant = Decimal("0.00001")  # 5 decimales para mostrar

        # Header
        head = {"type": "header", "func": func_str, "method": method}
        yield f"data: {json.dumps(head)}\n\n"

        nonlocal xl, xu, fxl, fxu
        while error_percent > tol_percent and iter_count < max_iter:
            iter_count += 1

            # compute xr
            if method == "biseccion":
                xr = (xl + xu) / 2
            elif method in ("falsa", "falsa_posicion", "regula_falsi", "falsaposicion"):
                # use high precision numeric then convert to Fraction from its decimal repr
                fxl_num = N(fxl, digits + 20)
                fxu_num = N(fxu, digits + 20)
                num_sym = (xl * fxu_num) - (xu * fxl_num)
                den_sym = fxu_num - fxl_num
                xr_val = N(num_sym / den_sym, digits + 20)
                # convert sympy float string to Fraction to keep rational display
                xr = Fraction(str(xr_val))
            else:
                err = {"type": "error", "message": f"Método no reconocido: {method}"}
                yield f"data: {json.dumps(err)}\n\n"
                return

            # evaluate f at xr
            fxr = eval_f(f_expr, x, xr, digits + 20)

            # error (relative %)
            if xr_old is not None:
                xr_dec = Decimal(xr.numerator) / Decimal(xr.denominator)
                xr_old_dec = Decimal(xr_old.numerator) / Decimal(xr_old.denominator)
                if xr_dec == 0:
                    error_percent = Decimal("0")
                else:
                    error_percent = (abs((xr_dec - xr_old_dec) / xr_dec) * Decimal(100))
            else:
                error_percent = Decimal("100")

            # format display values (5 decimals)
            try:
                display_error = format(error_percent.quantize(quant), ".5f")
            except Exception:
                display_error = format(Decimal(str(float(error_percent))).quantize(quant), ".5f")

            def fmt_fraction_decimal(fr: Fraction):
                try:
                    d = (Decimal(fr.numerator) / Decimal(fr.denominator)).quantize(quant)
                    return format(d, ".5f")
                except Exception:
                    return str(fr)

            def fmt_sympy_decimal(sympy_val):
                try:
                    s = sympy_to_decimal_str(sympy_val, digits)
                    d = Decimal(s).quantize(quant)
                    return format(d, ".5f")
                except Exception:
                    try:
                        return format(float(sympy_val), ".5f")
                    except Exception:
                        return str(sympy_val)

            xl_dec_str = fmt_fraction_decimal(xl)
            xu_dec_str = fmt_fraction_decimal(xu)
            xr_dec_str = fmt_fraction_decimal(xr)
            fxl_dec_str = fmt_sympy_decimal(fxl)
            fxu_dec_str = fmt_sympy_decimal(fxu)
            fxr_dec_str = fmt_sympy_decimal(fxr)

            # send row
            row = {
                "type": "row",
                "iter": iter_count,
                "xl_frac": fraction_str(xl),
                "xu_frac": fraction_str(xu),
                "fxl_frac": decimal_to_fraction_str(sympy_to_decimal_str(fxl, digits)),
                "fxu_frac": decimal_to_fraction_str(sympy_to_decimal_str(fxu, digits)),
                "xr_frac": fraction_str(xr),
                "fxr_frac": decimal_to_fraction_str(sympy_to_decimal_str(fxr, digits)),
                "xl_dec": xl_dec_str,
                "xu_dec": xu_dec_str,
                "xr_dec": xr_dec_str,
                "fxl_dec": fxl_dec_str,
                "fxu_dec": fxu_dec_str,
                "fxr_dec": fxr_dec_str,
                "error_percent": display_error
            }
            yield f"data: {json.dumps(row)}\n\n"

            # update bracket according to sign logic requested
            s_fxl = sign_of(fxl)
            s_fxr = sign_of(fxr)

            # exact root found
            if s_fxr == 0:
                done_row = {
                    "type": "done",
                    "iter": iter_count,
                    "met": True,
                    "root_frac": fraction_str(xr),
                    "root_dec": xr_dec_str,
                    "final_error": display_error
                }
                yield f"data: {json.dumps(done_row)}\n\n"
                return

            if s_fxl * s_fxr < 0:
                xu = xr
                fxu = fxr
            elif s_fxl * s_fxr > 0:
                xl = xr
                fxl = fxr
            else:
                xl = xr
                fxl = fxr

            xr_old = xr

        # finished loop (either tol met or max iter)
        try:
            final_err_str = format(error_percent.quantize(quant), ".5f")
        except Exception:
            final_err_str = format(Decimal(str(float(error_percent))).quantize(quant), ".5f")

        # final xr is current mid-point (for bisection) or last xr computed
        final_xr_frac = None
        try:
            final_xr_frac = fraction_str(xr)
            final_xr_dec = xr_dec_str
        except Exception:
            final_xr_frac = None
            final_xr_dec = None

        done = {
            "type": "done",
            "iter": iter_count,
            "met": (error_percent <= tol_percent),
            "root_frac": final_xr_frac,
            "root_dec": final_xr_dec,
            "final_error": final_err_str
        }
        yield f"data: {json.dumps(done)}\n\n"

    return Response(stream_with_context(generate()), mimetype="text/event-stream", headers={
        "Cache-Control": "no-cache",
        "X-Accel-Buffering": "no"
    })

# Plot endpoint: returns Plotly HTML fragment (interactive)
@app.get("/plot")
def plot():
    from flask import Response, request
    import numpy as np
    import plotly.graph_objects as go
    import plotly.io as pio
    from sympy import symbols, sympify, lambdify

    func_str = request.args.get("func", "x**3 - x - 2")
    x = symbols('x')

    try:
        f_expr = sympify(func_str, locals={'x': x})
    except Exception as e:
        return Response(f"Error al interpretar f(x): {e}", status=400, mimetype="text/plain")

    # Función vectorizada
    f_lambda = lambdify(x, f_expr, "numpy")

    # Generamos un rango amplio de X para visualizar la función
    X = np.linspace(-20, 20, 2000)
    try:
        Y = f_lambda(X)
    except Exception:
        Y = [None] * len(X)

    # Reemplazamos infinitos, NaN o valores fuera de [-100, 100] por None
    Y_clean = [float(y) if np.isfinite(y) and abs(y) <= 100 else None for y in Y]

    fig = go.Figure()
    fig.add_hline(y=0, line_color="black", line_width=1)
    fig.add_vline(x=0, line_color="black", line_width=1)
    fig.add_trace(go.Scatter(x=X.tolist(), y=Y_clean, mode="lines", name=f"f(x) = {func_str}"))

    fig.update_layout(
        title="Gráfica Interactiva de la Función",
        xaxis_title="x",
        yaxis_title="f(x)",
        template="plotly_white",
        hovermode="x unified",
        height=560,
        yaxis=dict(range=[-100, 100])
    )

    graph_html = pio.to_html(fig, full_html=False)
    return Response(graph_html, mimetype="text/html")


# -------------------- Run --------------------
if __name__ == "__main__":
    app.run(debug=True)
