#!/usr/bin/env python3
"""Confere os catálogos de idiomas.py contra o código: rode depois de mexer em texto da interface.

  1. todo tr("...") / trn("...") do tui.py e do janela.py tem tradução (em inglês e em japonês);
  2. toda frase do backend (Erro, avisa, termina, prog.item) tem molde em MENSAGENS, ou é só dados;
  3. as marcas {x} e o markup [b] de cada tradução são os mesmos do português;
  4. os textos que a página do celular troca ainda existem no disco;
  5. lista os textos em português que sobraram fora do tr (para olhar: nem todo é da tela).
"""
import ast
import re
import sys
from pathlib import Path

sys.dont_write_bytecode = True
RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
import idiomas  # noqa: E402

erros = []


def molde(n):
    if isinstance(n, ast.Constant) and isinstance(n.value, str):
        return n.value
    if isinstance(n, ast.JoinedStr):
        return "".join(v.value if isinstance(v, ast.Constant) else "{}" for v in n.values)
    if isinstance(n, ast.BinOp) and isinstance(n.op, ast.Add):
        a, b = molde(n.left), molde(n.right)
        return (a if a is not None else "{}") + (b if b is not None else "{}")
    return None


def so_marcas(s):
    return re.sub(r"\{\w*\}", "{}", s)


# 1. os tr
for nome in ("tui.py", "janela.py"):
    for n in ast.walk(ast.parse((RAIZ / nome).read_text())):
        if isinstance(n, ast.Call) and getattr(n.func, "id", "") in ("tr", "trn"):
            for a in n.args[:1 if n.func.id == "tr" else 2]:
                if isinstance(a, ast.Constant) and a.value not in idiomas.TEXTOS:
                    erros.append(f"{nome}:{n.lineno}: sem tradução: {a.value!r}")

# 2. o backend
moldes = {so_marcas(c) for c in idiomas.MENSAGENS}
vistos = set()
for nome in ("disco", "mock/backend.py"):
    for n in ast.walk(ast.parse((RAIZ / nome).read_text())):
        s = None
        if isinstance(n, ast.Call):
            f = getattr(n.func, "id", getattr(n.func, "attr", ""))
            if f in ("Erro", "avisa", "termina") and n.args:
                s = molde(n.args[0])
        elif isinstance(n, ast.Assign) and getattr(n.targets[0], "attr", "") == "item":
            s = molde(n.value)
        # as que são só dados, e a mensagem de instalar que nunca chega à interface
        if s and re.search(r"[^\W\d_]{2}", re.sub(r"\{\}", "", s)) and s not in vistos \
                and not s.startswith("a interface não está instalada") \
                and s not in ("{} GB -> {}", "  {} {} ({}): ok"):
            vistos.add(s)
            variantes = {s, s.replace("{}{}", "{}"), s.replace("lado{}", "lado{}")}
            if not variantes & moldes:
                erros.append(f"{nome}:{n.lineno}: frase do backend sem molde: {s!r}")

# 3. as marcas e o markup
for catalogo in (idiomas.TEXTOS, idiomas.MENSAGENS):
    for pt, par in catalogo.items():
        for lingua, txt in zip(("en", "ja"), par):
            if not txt.strip():
                erros.append(f"vazia em {lingua}: {pt!r}")
            sobra = set(re.findall(r"\{(\w+)\}", txt)) - set(re.findall(r"\{(\w+)\}", pt))
            if sobra:
                erros.append(f"{lingua}: marca {sobra} que o português não tem: {pt!r}")
            if sorted(re.findall(r"\[/?(?:b|dim)?\]", pt)) != sorted(re.findall(r"\[/?(?:b|dim)?\]", txt)):
                erros.append(f"{lingua}: markup diferente: {pt!r} -> {txt!r}")

# a página do celular troca textos do disco: se um deles mudou lá, a troca não acontece
pagina = re.search(r'PAGINA_FOTOS = """(.*?)"""', (RAIZ / "disco").read_text(), re.S)[1].replace("\\\\", "\\")
for pt, *_ in idiomas._PAGINA:
    if pt not in pagina:
        erros.append(f"página do celular: não achei {pt!r} no disco")

print("\n".join(erros) or "catálogos em dia")

# 5. o que sobrou (só para olhar)
if "--sobras" in sys.argv:
    arvore = ast.parse((RAIZ / "tui.py").read_text())
    dentro, docs = set(), set()
    for n in ast.walk(arvore):
        if isinstance(n, ast.Call) and getattr(n.func, "id", "") in ("tr", "trn"):
            dentro.update(id(x) for x in ast.walk(n))
        if isinstance(n, (ast.Module, ast.ClassDef, ast.FunctionDef)) and isinstance(n.body[0], ast.Expr):
            docs.add(id(n.body[0].value))
    for n in ast.walk(arvore):
        if isinstance(n, (ast.Constant, ast.JoinedStr)) and id(n) not in dentro and id(n) not in docs:
            s = molde(n)
            if s and re.search(r"[a-zà-ú]{3}", s) and (" " in s.strip() or re.search(r"[à-úÀ-Ú]", s)) and len(s) < 400:
                print(f"  {n.lineno}: {s!r}")
sys.exit(1 if erros else 0)
