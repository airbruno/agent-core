"""As sondas, por ficha. Cada módulo expõe `SONDAS`, uma lista de `sondagem.sonda.Sonda`."""

import importlib
import pkgutil


def todas():
    """Todas as sondas de todos os módulos deste pacote, na ordem dos módulos."""
    sondas = []
    for modulo in sorted(m.name for m in pkgutil.iter_modules(__path__) if not m.name.startswith("_")):
        sondas += importlib.import_module(f"{__name__}.{modulo}").SONDAS
    ids = [s.id for s in sondas]
    repetidos = sorted({i for i in ids if ids.count(i) > 1})
    if repetidos:
        raise ValueError(f"ids de sonda repetidos: {', '.join(repetidos)}")
    return sondas
