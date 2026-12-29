"""Hand-worked cases for the exit simulator. Run: python3 test_checks.py"""
import ast, numpy as np
src = open("exits.py").read(); fn = next(n for n in ast.parse(src).body if isinstance(n, ast.FunctionDef) and n.name == "sim")
ns = {}; exec(compile(ast.Module([fn], []), "sim", "exec"), ns); sim = ns["sim"]
A = lambda *x: np.array(x, float); eq = lambda a, b: np.testing.assert_allclose(a, b, atol=1e-12)
# entry 100, ATR 2
eq(sim(A(100, 101), A(101, 103), A(99, 100), A(101, 102), 2), (.02, 2))                           # time only
eq(sim(A(100, 99), A(101, 99), A(99, 96), A(99, 97), 2, stop=1.5), (-.03, 2))                    # stop at 97
eq(sim(A(100, 90), A(101, 92), A(99, 89), A(99, 91), 2, stop=1.5), (-.10, 2))                    # gap through: fills at open
eq(sim(A(100, 100), A(105, 100), A(96, 99), A(104, 100), 2, stop=1.5, thirds=True), (-.03, 1))   # both in one bar: stop first
# R=3: +1.5R=104.5 hit day 1, stop to breakeven, day 2 back to 100 -> 1/3 of 4.5
eq(sim(A(100, 103), A(105, 103), A(99, 99), A(104, 99.5), 2, stop=1.5, thirds=True), (.015, 2))
# both targets day 1 (104.5, 109), close 110 -> trail 107; day 2 low 106 -> (4.5+9+7)/3
eq(sim(A(100, 109), A(111, 110), A(99, 106), A(110, 106), 2, stop=1.5, thirds=True), ((4.5 + 9 + 7) / 300, 2))
print("6 of 6 exit cases match hand calculation")
