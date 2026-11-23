"""Configuracion: lee CODEVEIL_HOME/config.json con valores por defecto."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Dict

DEFAULT_PORT = 8765
# Mantenimiento de chats (10, seccion 3): un chat sin actividad se
# archiva tras DEFAULT_ARCHIVE_DAYS; uno archivado se borra tras
# DEFAULT_DELETE_DAYS.
DEFAULT_ARCHIVE_DAYS = 7
DEFAULT_DELETE_DAYS = 30
MAX_DAYS = 3650
DEFAULT_WORKSPACE_NAME = "CodeveilTrabajo"
# Nombres antiguos (el proyecto se llamaba "ofuscador"): se siguen
# aceptando para no perder datos existentes. No renombrar ni borrar.
LEGACY_HOME_ENV = "OFUSCADOR_HOME"
LEGACY_HOME_NAME = ".ofuscador"
LEGACY_WORKSPACE_NAME = "OfuscadorTrabajo"
DEFAULT_API_TIMEOUT = 120


def default_home() -> Path:
    """Devuelve la carpeta de datos local (CODEVEIL_HOME).

    Orden: CODEVEIL_HOME, OFUSCADOR_HOME (legado), ~/.codeveil si existe,
    ~/.ofuscador (legado) si existe y se usa en su sitio, ~/.codeveil.
    """
    env_home = os.environ.get("CODEVEIL_HOME")
    if env_home:
        return Path(env_home).expanduser()
    legacy_env = os.environ.get(LEGACY_HOME_ENV)
    if legacy_env:
        return Path(legacy_env).expanduser()
    nuevo = Path.home() / ".codeveil"
    if not nuevo.exists():
        legado = Path.home() / LEGACY_HOME_NAME
        if legado.exists():
            return legado
    return nuevo


def default_workspace_root() -> Path:
    """Devuelve la carpeta de trabajo por defecto (fuera de CODEVEIL_HOME)."""
    nuevo = Path.home() / DEFAULT_WORKSPACE_NAME
    if not nuevo.exists():
        legado = Path.home() / LEGACY_WORKSPACE_NAME
        if legado.exists():
            return legado
    return nuevo


# Claves antiguas -> claves actuales (ingles) de config.json. Se aceptan
# al leer; si vienen ambas gana la actual. Si dos antiguas apuntan a la
# misma clave gana la primera de esta tabla (chat_expiration_days antes
# que dias). Al guardar desde Ajustes solo se escriben las actuales
# (ajustes.py). chat_expiration_days (antes: dias para BORRAR un chat)
# se lee ahora como los dias para ARCHIVARLO.
LEGACY_KEYS = {
    "proveedores": "providers",
    "modelo_por_defecto": "default_model",
    "api_timeout": "timeout",
    "chat_expiration_days": "chat_archive_after_days",
    "dias": "chat_archive_after_days",
    "acceso_vistas": "view_access",
    "puerto": "port",
    "ia_root": "ai_root",
    "equipos": "teams",
}
_LEGACY_PROVIDER = {"nombre": "name", "tipo": "type", "modelos": "models"}
_LEGACY_MODEL = {
    "nombre": "name",
    "razonamiento_mostrar": "reasoning_display",
    "razonamiento_pedir": "reasoning_effort",
}
_LEGACY_DEFAULT = {"proveedor": "provider", "modelo": "model"}

# Razonamiento por modelo (claves reasoning_display y reasoning_effort).
# Mostrar: hidden (no se muestra; se guarda igual), final (plegado al
# final, por defecto) o live (en vivo mientras responde, con streaming).
# Pedir: default (no se manda nada, por defecto), low, medium o high.
# La pagina usa los valores en espanol (no/final/vivo y
# defecto/bajo/medio/alto); se aceptan ambos al leer.
REASONING_DISPLAY = ("hidden", "final", "live")
REASONING_EFFORT = ("default", "low", "medium", "high")
DEFAULT_REASONING_DISPLAY = "final"
DEFAULT_REASONING_EFFORT = "default"
DISPLAY_PAGINA = {"hidden": "no", "final": "final", "live": "vivo"}
EFFORT_PAGINA = {"default": "defecto", "low": "bajo", "medium": "medio", "high": "alto"}
_DISPLAY_DESDE_PAGINA = {v: k for k, v in DISPLAY_PAGINA.items()}
_EFFORT_DESDE_PAGINA = {v: k for k, v in EFFORT_PAGINA.items()}


def _rename(item: Any, legacy: Dict[str, str]) -> Any:
    """Copia de un dict con las claves viejas renombradas (gana la
    actual; entre dos viejas, la primera de la tabla)."""
    if not isinstance(item, dict):
        return item
    out = {key: value for key, value in item.items() if key not in legacy}
    for old, new in legacy.items():
        if old in item and new not in out:
            out[new] = item[old]
    return out


def _normalize_model(item: Any) -> Any:
    """Modelo con claves en ingles. Los valores de razonamiento de la
    pagina (no/vivo, defecto/bajo/...) pasan a los de config.json. El
    `reasoning: true/false` antiguo (solo un rotulo) se reemplaza por
    reasoning_display="final" y reasoning_effort="default", que es lo
    que hacia: leer el razonamiento si llega, sin pedirlo."""
    out = _rename(item, _LEGACY_MODEL)
    if not isinstance(out, dict):
        return out
    if "reasoning_display" in out:
        valor = out["reasoning_display"]
        out["reasoning_display"] = _DISPLAY_DESDE_PAGINA.get(valor, valor)
    if "reasoning_effort" in out:
        valor = out["reasoning_effort"]
        out["reasoning_effort"] = _EFFORT_DESDE_PAGINA.get(valor, valor)
    if "reasoning" in out:
        del out["reasoning"]
        out.setdefault("reasoning_display", DEFAULT_REASONING_DISPLAY)
        out.setdefault("reasoning_effort", DEFAULT_REASONING_EFFORT)
    return out


def _normalize_provider(item: Any) -> Any:
    out = _rename(item, _LEGACY_PROVIDER)
    if isinstance(out, dict) and isinstance(out.get("models"), list):
        out["models"] = [_normalize_model(m) for m in out["models"]]
    return out


def model_reasoning(model: Any):
    """(reasoning_display, reasoning_effort) validos de un modelo de la
    config; un valor ausente o desconocido usa el por defecto."""
    model = _normalize_model(model) if isinstance(model, dict) else {}
    display = model.get("reasoning_display")
    effort = model.get("reasoning_effort")
    if display not in REASONING_DISPLAY:
        display = DEFAULT_REASONING_DISPLAY
    if effort not in REASONING_EFFORT:
        effort = DEFAULT_REASONING_EFFORT
    return display, effort


def find_model(config: Dict[str, Any], provider: str, model: str):
    """Dict del modelo `model` del proveedor `provider`, o None."""
    for item in (config or {}).get("providers") or []:
        if isinstance(item, dict) and str(item.get("name") or "") == provider:
            for entry in item.get("models") or []:
                if isinstance(entry, dict) and str(entry.get("id") or "") == model:
                    return entry
    return None


def model_for_page(model: Any) -> Dict[str, Any]:
    """Modelo para la pagina: id, nombre y razonamiento en espanol."""
    if isinstance(model, dict):
        ident = str(model.get("id") or "")
        nombre = str(model.get("name") or model.get("nombre") or ident)
    else:
        ident = nombre = str(model or "")
    display, effort = model_reasoning(model)
    return {
        "id": ident,
        "nombre": nombre,
        "razonamiento_mostrar": DISPLAY_PAGINA[display],
        "razonamiento_pedir": EFFORT_PAGINA[effort],
    }


def normalize_config(raw: Any) -> Dict[str, Any]:
    """Unico punto de normalizacion: claves actuales (ingles) o antiguas
    (espanol) de config.json -> estructura interna solo con claves en
    ingles. Si vienen ambas gana la inglesa. Idempotente. No agrega
    defaults ni descarta claves desconocidas."""
    if not isinstance(raw, dict):
        return {}
    out = _rename(raw, LEGACY_KEYS)
    if isinstance(out.get("providers"), list):
        out["providers"] = [_normalize_provider(p) for p in out["providers"]]
    if isinstance(out.get("default_model"), dict):
        out["default_model"] = _rename(out["default_model"], _LEGACY_DEFAULT)
    return out


def load_config(home: Path | None = None) -> Dict[str, Any]:
    """Lee CODEVEIL_HOME/config.json y devuelve el dict con defaults aplicados.

    Todas las claves son opcionales. Si el archivo no existe o esta mal
    formado, se devuelven solo los valores por defecto. Las claves son
    en ingles (providers, default_model, timeout,
    chat_archive_after_days, chat_delete_after_archived_days,
    view_access, port, ai_root, teams...); se aceptan tambien las
    antiguas (normalize_config). Cada proveedor de
    `providers` es {name, type ("openai" por defecto o "anthropic"),
    baseURL, models: [{id, name, reasoning_display, reasoning_effort}]}
    (ver REASONING_DISPLAY y REASONING_EFFORT) y puede llevar timeout y
    max_tokens. La API key NUNCA va aqui: vive en
    CODEVEIL_HOME/api_key_<name>.txt o en CODEVEIL_API_KEY_<NAME>.
    """
    base: Dict[str, Any] = {
        "teams": [],
        "workspace_root": str(default_workspace_root()),
        "ai_root": None,
        "cli_instructions_filename": None,
        "ignore_files": [],
        "chat_archive_after_days": DEFAULT_ARCHIVE_DAYS,
        "chat_delete_after_archived_days": DEFAULT_DELETE_DAYS,
        "default_mode": "carpeta",
        "port": DEFAULT_PORT,
        "providers": [],
        "default_model": None,
        # Segundos de espera por llamada al modelo (modo api).
        "timeout": DEFAULT_API_TIMEOUT,
        # Plugins de acceso a vistas activos (lista de nombres, por
        # ejemplo ["view_binding"]); None: todos los registrados (04 I).
        "view_access": None,
    }
    config_home = home if home is not None else default_home()
    config_file = config_home / "config.json"
    if not config_file.is_file():
        return base
    try:
        with open(config_file, "r", encoding="utf-8") as handle:
            user_values = json.load(handle)
    except (OSError, ValueError):
        return base
    if not isinstance(user_values, dict):
        return base
    for key, value in normalize_config(user_values).items():
        if key in base:
            base[key] = value
    return base


def maintenance_days(config: Dict[str, Any]):
    """(dias para archivar, dias para borrar archivados) validos de la
    config; un valor ausente o fuera de 1..3650 usa el por defecto."""
    def dias(clave: str, defecto: int) -> int:
        valor = (config or {}).get(clave)
        if isinstance(valor, bool):
            return defecto
        try:
            numero = int(valor)
        except (TypeError, ValueError):
            return defecto
        return numero if 1 <= numero <= MAX_DAYS else defecto

    return (
        dias("chat_archive_after_days", DEFAULT_ARCHIVE_DAYS),
        dias("chat_delete_after_archived_days", DEFAULT_DELETE_DAYS),
    )
