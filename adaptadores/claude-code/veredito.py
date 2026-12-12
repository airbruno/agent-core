#!/usr/bin/env python3
"""Confere o formato de um veredito antes de publicar, com o mesmo leitor do gate (topicos.py).

Uso (o texto do veredito vem pela entrada padrão, num heredoc com delimitador entre aspas, ou de um arquivo):

    python3 "$CLAUDE_PROJECT_DIR/.claude/hooks/agent-core-veredito.py" revisor --rodada 2 <<'EOF'
    Rodada 2 de 3
    ...
    EOF

    python3 "$CLAUDE_PROJECT_DIR/.claude/hooks/agent-core-veredito.py" seguranca --pr-final --sha <sha> <<'EOF'
    Segurança — Revisão do PR final
    Commit: <sha>
    Tópicos: nenhum
    Veredito: APROVADO
    EOF

Sai com 0 e "ok" quando o texto está no formato; com 1 e a lista do que corrigir, quando não; com 2 em uso
errado ou quando não consegue ler o arquivo ou o topicos.py. Só lê: não publica nada, não chama a rede. O formato é o do docs/CONTRATO.md ("Veredito do revisor" e
"Vereditos do PR final"); para o PR final, o teste final é o `ler_veredito` do topicos.py, o mesmo do gate.
"""

import argparse
import importlib.util
import re
import sys
import unicodedata
from pathlib import Path

PASTA = Path(__file__).resolve().parent
TIPOS = ("revisor", "juridico", "seguranca")
PREFIXOS = {"revisor": "", "juridico": "Jurídico — ", "seguranca": "Segurança — "}
VALORES = {"revisor": ("APROVADO", "MUDANÇAS NECESSÁRIAS"),
           "juridico": ("APROVADO", "MUDANÇAS NECESSÁRIAS", "DONO DECIDE"),
           "seguranca": ("APROVADO", "MUDANÇAS NECESSÁRIAS")}
RE_SHA = re.compile(r"^[0-9a-f]{40}$")


def carregar_topicos():
    """O topicos.py ao lado: `agent-core-topicos.py` no projeto, `topicos.py` no agent-core."""
    for nome in ("agent-core-topicos.py", "topicos.py"):
        caminho = PASTA / nome
        if caminho.is_file():
            spec = importlib.util.spec_from_file_location("agent_core_topicos_veredito", caminho)
            modulo = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(modulo)
            return modulo
    raise FileNotFoundError("topicos.py não encontrado ao lado do validador")


def _nfc(texto):
    return unicodedata.normalize("NFC", texto)


def _primeira(texto):
    return next((l.strip() for l in texto.split("\n") if l.strip()), "")


def _valores_soltos(texto, tipo):
    """Os valores de veredito citados no texto como palavra inteira (MUDANÇAS NECESSÁRIAS não conta como APROVADO)."""
    achados = set()
    for v in VALORES[tipo]:
        if re.search(rf"(?<![\wÀ-ÿ]){re.escape(v)}(?![\wÀ-ÿ])", texto):
            achados.add(v)
    if "APROVADO" in achados and re.search(r"PLANO APROVADO", texto) and not re.search(
            r"(?<![\wÀ-ÿ])(?<!PLANO )APROVADO(?![\wÀ-ÿ])", texto):
        achados.discard("APROVADO")
    return achados


def conferir_tarefa(texto, tipo, rodada=None):
    """Veredito de PR de tarefa: primeira linha `[Jurídico — |Segurança — ]Rodada N de 3` e um só valor."""
    problemas, avisos = [], []
    primeira = _primeira(texto)
    esperado = rf"^{re.escape(PREFIXOS[tipo])}Rodada ([1-3]) de 3$"
    m = re.match(esperado, primeira)
    if not m:
        exemplo = f"{PREFIXOS[tipo]}Rodada {rodada or 'N'} de 3"
        problemas.append(f"a primeira linha precisa ser exatamente {exemplo!r}, sem negrito, título ou outro texto "
                         f"(veio {primeira!r})")
    elif rodada is not None and int(m.group(1)) != rodada:
        problemas.append(f"esta é a rodada {rodada}, mas a primeira linha diz {primeira!r}: conte os vereditos "
                         "anteriores no PR (a conferência de conflito de merge não conta)")
    valores = _valores_soltos(texto, tipo)
    if not valores:
        problemas.append(f"falta o veredito: {' ou '.join(VALORES[tipo])}")
    elif len(valores) > 1:
        problemas.append(f"o texto traz mais de um veredito ({', '.join(sorted(valores))}): deixe só o que vale e "
                         "reescreva a prosa sem citar o outro (por exemplo, 'o ponto da rodada anterior foi resolvido')")
        if tipo == "juridico" and "DONO DECIDE" in valores:
            problemas.append("o gate lê DONO DECIDE em qualquer lugar de um comentário do jurídico e trava a feature "
                             "para o dono: só escreva DONO DECIDE quando for o seu veredito")
    if m and m.group(1) == "3" and valores == {"MUDANÇAS NECESSÁRIAS"} and tipo == "revisor":
        avisos.append("rodada 3 sem aprovação: marque a sub-issue como agente:bloqueada e chame o dono do projeto")
    return problemas, avisos


def conferir_pr_final(texto, tipo, sha, topicos):
    """Veredito do PR final: lido pelo `ler_veredito` do gate, no sha certo e com valores exatos."""
    problemas, avisos = [], []
    cabeca = f"{PREFIXOS[tipo]}Revisão do PR final"
    primeira = _primeira(texto)
    if primeira != cabeca:
        problemas.append(f"a primeira linha precisa ser exatamente {cabeca!r}, sem negrito, título ou outro texto "
                         f"(veio {primeira!r}); fora disso o gate não reconhece o veredito")
        return problemas, avisos
    v = topicos.ler_veredito({"corpo": texto, "editado": False})
    if v is None or v["tipo"] != tipo:
        problemas.append("o gate não reconhece este comentário como veredito do PR final")
        return problemas, avisos
    if "ilegivel" in v:
        problemas.append(f"o gate não consegue ler o veredito: {v['ilegivel']} (cada uma das linhas Commit:, Tópicos: "
                         "e Veredito: aparece uma vez, no começo da linha)")
        return problemas, avisos
    if not RE_SHA.match(v["commit"]):
        problemas.append(f"Commit: precisa do sha completo, 40 caracteres hexadecimais (veio {v['commit']!r})")
    elif sha and v["commit"] != sha.lower():
        problemas.append(f"Commit: {v['commit']} não é o commit atual do PR ({sha.lower()}): revise o commit atual")
    if v["veredito"] not in VALORES[tipo]:
        problemas.append(f"Veredito: precisa ser exatamente {' ou '.join(VALORES[tipo])}, sem pontuação nem negrito "
                         f"(veio {v['veredito']!r}); o gate só libera APROVADO exato")
    if tipo == "juridico" and v["veredito"] != "DONO DECIDE" and re.search(r"\bDONO DECIDE\b", texto):
        problemas.append("o texto cita DONO DECIDE, mas o veredito é outro: o gate lê DONO DECIDE em qualquer lugar "
                         "de um comentário do jurídico e trava a feature para o dono; tire a menção")
    if tipo == "revisor" and v["juridico"] not in ("sim", "não"):
        problemas.append("falta a linha 'Jurídico: sim' ou 'Jurídico: não' (na dúvida, sim)")
    if re.search(r"Rodada\s+\d+\s+de\s+3", texto):
        problemas.append("o veredito do PR final não conta rodada: tire a linha 'Rodada N de 3'")
    fora = [t for t in v["topicos"] if t not in topicos.TOPICOS]
    if fora:
        avisos.append(f"{', '.join(fora)} não é tópico da lista do contrato ({', '.join(topicos.TOPICOS)}); o gate "
                      "conta como tópico sensível do mesmo jeito. Corrija se for erro de digitação")
    if v["topicos"] and v["veredito"] == "APROVADO":
        avisos.append(f"o tópico sensível ({', '.join(v['topicos'])}) deixa o PR final para o dono, mesmo aprovado")
    return problemas, avisos


def main(argv=None, entrada=None, saida=None):
    saida = saida or sys.stdout
    p = argparse.ArgumentParser(description="Confere o formato de um veredito antes de publicar.")
    p.add_argument("tipo", choices=TIPOS)
    p.add_argument("arquivo", nargs="?", default="-", help="arquivo com o texto; '-' ou nada lê a entrada padrão")
    p.add_argument("--pr-final", action="store_true", help="veredito do PR final (Revisão do PR final)")
    p.add_argument("--sha", help="o commit atual do PR final, que o veredito revisou")
    p.add_argument("--rodada", type=int, choices=(1, 2, 3), help="a rodada que este veredito deve ter")
    # Intercalado: `revisor --rodada 2 arquivo` (a ordem que a seção Ambiente ensina) também vale no Python 3.11,
    # cujo parse_args não aceita o posicional opcional depois de uma opção.
    a = p.parse_intermixed_args(argv)
    if a.pr_final and not a.sha:
        p.error("--pr-final pede --sha <commit atual do PR>")
    if a.pr_final and a.rodada:
        p.error("o veredito do PR final não conta rodada")
    try:
        texto = (entrada if entrada is not None else
                 sys.stdin.read() if a.arquivo == "-" else Path(a.arquivo).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError) as erro:
        print(f"erro: não deu para ler {a.arquivo}: {erro}", file=saida)
        return 2
    texto = _nfc(texto)
    if not texto.strip():
        print("erro: texto vazio", file=saida)
        return 1
    if a.pr_final:
        try:
            topicos = carregar_topicos()
        except (OSError, ImportError) as erro:
            print(f"erro: {erro}; rode o gerar.py de novo para copiar o topicos.py", file=saida)
            return 2
        problemas, avisos = conferir_pr_final(texto, a.tipo, a.sha, topicos)
    else:
        problemas, avisos = conferir_tarefa(texto, a.tipo, a.rodada)
    for aviso in avisos:
        print(f"aviso: {aviso}", file=saida)
    if problemas:
        print("Corrija antes de publicar:", file=saida)
        for problema in problemas:
            print(f"- {problema}", file=saida)
        return 1
    print("ok: o veredito está no formato do contrato" + (" e o gate o lê" if a.pr_final else ""), file=saida)
    return 0


if __name__ == "__main__":
    sys.exit(main())
