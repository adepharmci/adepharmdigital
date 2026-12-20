"""Couverture de lignes SANS outil externe (Python 3.12 : sys.monitoring).

    python tests/coverage_report.py            # lance toute la suite et affiche la couverture
    python tests/coverage_report.py --min 85   # échoue (code 1) si la couverture d'app.py passe sous 85 %

Affiche aussi les routes jamais exécutées par un test : une route sans test est une route qui peut casser sans que personne le voie.
"""
import argparse
import ast
import os
import sys
import types
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FILES = [os.path.join(ROOT, "app.py"), os.path.join(ROOT, "reports.py")]


def executable_lines(code):
    lines = {l for _, _, l in code.co_lines() if l}
    for c in code.co_consts:
        if isinstance(c, types.CodeType):
            lines |= executable_lines(c)
    return lines


def routes_of(tree):
    for n in ast.walk(tree):
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for d in n.decorator_list:
                if isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute) and isinstance(d.func.value, ast.Name) and d.func.value.id == "app" \
                        and d.func.attr in ("get", "post", "put", "delete", "patch", "route") and d.args and isinstance(d.args[0], ast.Constant):
                    yield n, f"{d.func.attr.upper()} {d.args[0].value}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--min", type=float, default=0, help="seuil minimal de couverture d'app.py, en %%")
    ap.add_argument("--min-routes", type=int, default=0, help="nombre maximal de routes sans aucun test")
    args = ap.parse_args()
    if not hasattr(sys, "monitoring"):
        sys.exit("Python 3.12 ou plus est nécessaire pour mesurer la couverture.")
    os.chdir(ROOT)
    sys.path[:0] = [ROOT, os.path.join(ROOT, "tests")]
    hit = {f: set() for f in FILES}
    mon = sys.monitoring
    mon.use_tool_id(3, "couverture")

    def on_line(code, line):
        if code.co_filename in hit:
            hit[code.co_filename].add(line)
        return mon.DISABLE  # chaque ligne n'est comptée qu'une fois : mesure rapide

    mon.register_callback(3, mon.events.LINE, on_line)
    mon.set_events(3, mon.events.LINE)
    res = unittest.TextTestRunner(verbosity=0, stream=open(os.devnull, "w")).run(unittest.defaultTestLoader.discover(os.path.join(ROOT, "tests")))
    mon.set_events(3, 0)
    print(f"{res.testsRun} tests, {len(res.failures)} échec(s), {len(res.errors)} erreur(s)")
    for t, tb in res.failures + res.errors:
        print("  ÉCHEC :", t, "\n", tb[-600:])
    pct = {}
    uncovered_routes = []
    for f in FILES:
        src = open(f, encoding="utf-8").read()
        allx = executable_lines(compile(src, f, "exec"))
        pct[os.path.basename(f)] = 100 * len(allx & hit[f]) / len(allx)
        print(f"{os.path.basename(f):12s} {len(allx & hit[f]):5d} / {len(allx):5d} lignes  = {pct[os.path.basename(f)]:.1f} %")
        for n, route in routes_of(ast.parse(src)):
            body = {l for l in allx if n.body[0].lineno <= l <= n.end_lineno}
            if body and not (body & hit[f]):
                uncovered_routes.append(route)
    print(f"routes sans aucun test : {len(uncovered_routes)}" + ("".join(f"\n   {r}" for r in uncovered_routes)))
    ok = not res.failures and not res.errors
    if pct["app.py"] < args.min:
        print(f"ÉCHEC : couverture d'app.py {pct['app.py']:.1f} % < seuil {args.min} %")
        ok = False
    if len(uncovered_routes) > args.min_routes:
        print(f"ÉCHEC : {len(uncovered_routes)} route(s) sans test (maximum toléré : {args.min_routes})")
        ok = False
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
