"""Chats: modelo de datos, almacenamiento y validacion de rutas
(10, secciones 2 y 3).

Un Chat guarda su mapa de alias, su historial de turnos y su libro de
bloques. Los textos reales del humano (objetivo y mensajes) se guardan
reales en el JSON del chat, que vive solo en CODEVEIL_HOME; el codigo
se guarda solo ofuscado en las versiones de bloque. ChatStore guarda un
JSON por chat en home/chats con escritura atomica y permisos 0o600
cuando el sistema lo permite.

check_paths valida la disposicion de carpetas al arrancar y rechaza con
ChatError las combinaciones peligrosas; los casos de solo aviso se
devuelven como lista de mensajes.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from .mapping import Mapping

CHAT_ID_RE = r"^\d{8}-\d{6}-[0-9a-f]{4}$"
CHAT_VERSION = 1
MARKER_NAME = ".codeveil-chat"
# Marcador antiguo (legado): carpetas de trabajo creadas antes del cambio.
LEGACY_MARKER_NAME = ".ofuscador-chat"
TIME_FORMAT = "%Y-%m-%dT%H:%M:%S"
MAX_VERSIONS = 5

MODES = ("carpeta", "api")
# Solo dos estados (10, seccion 2): activo o archivado (solo lectura).
STATUS_ACTIVE = "activo"
STATUS_ARCHIVED = "archivado"
# Estados viejos -> actuales (from_json migra al cargar).
LEGACY_STATUS = {"abierto": STATUS_ACTIVE, "cerrado": STATUS_ARCHIVED}
ARCHIVED_MESSAGE = "chat archivado: desarchivalo para continuar"
# Titulo provisional de un chat nuevo hasta que llega el automatico.
TITULO_NUEVO = "Nuevo chat"


class ChatError(Exception):
    """Error de chats y modo carpeta.

    Los mensajes nunca incluyen codigo ni nombres reales (02, regla 16).
    """


def now_iso() -> str:
    """Momento actual en ISO 8601 UTC."""
    return datetime.now(timezone.utc).strftime(TIME_FORMAT)


def normalize_text(text: str) -> str:
    """Normaliza saltos de linea y quita los del final (10, seccion 4)."""
    return (text or "").replace("\r\n", "\n").replace("\r", "\n").rstrip("\n")


def atomic_write_text(path: str, text: str, restricted: bool = False) -> None:
    """Escritura atomica en UTF-8 (02, reglas 14 y 17).

    El archivo temporal se crea en la MISMA carpeta que el destino y se
    reemplaza con os.replace. Con restricted=True se pide chmod 0o600
    para el temporal (el sistema puede ignorarlo).
    """
    directory = os.path.dirname(os.path.abspath(path))
    os.makedirs(directory, exist_ok=True)
    handle = tempfile.NamedTemporaryFile(
        "w", encoding="utf-8", dir=directory, delete=False, newline=""
    )
    try:
        with handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        if restricted:
            try:
                os.chmod(handle.name, 0o600)
            except OSError:
                pass
        os.replace(handle.name, path)
    except BaseException:
        try:
            os.unlink(handle.name)
        except OSError:
            pass
        raise


@dataclass
class BlockVersion:
    """Una version guardada del texto ofuscado de un bloque (10, 2)."""

    n: int
    origin: str
    obf_text: str
    turn: int


@dataclass
class BlockRecord:
    """Estado de un bloque: archivo, etiqueta y versiones (10, 2)."""

    block_id: str
    filename_real: str
    label: str = ""
    file_alias: str = ""
    is_new: bool = False
    deleted: bool = False
    versions: list = field(default_factory=list)

    def last_version(self):
        """Ultima version guardada, o None si no tiene."""
        return self.versions[-1] if self.versions else None

    def add_version(self, origin: str, obf_text: str, turn: int) -> BlockVersion:
        """Agrega una version y conserva solo las ultimas 5 (10, 2)."""
        previous = self.versions[-1] if self.versions else None
        version = BlockVersion(
            n=(previous.n + 1) if previous is not None else 1,
            origin=origin,
            obf_text=obf_text,
            turn=turn,
        )
        self.versions.append(version)
        if len(self.versions) > MAX_VERSIONS:
            del self.versions[: len(self.versions) - MAX_VERSIONS]
        return version


@dataclass
class Turn:
    """Un turno: mensaje del humano o respuesta de la IA (10, 2)."""

    n: int
    role: str
    text: str
    at: str
    meta: dict = field(default_factory=dict)


@dataclass
class Chat:
    """Estado completo de un chat (10, seccion 2)."""

    id: str
    title: str
    goal: str
    mode: str
    status: str
    terms: list
    mapping: "Mapping"
    blocks: list = field(default_factory=list)
    turns: list = field(default_factory=list)
    pending_requests: list = field(default_factory=list)
    resolved_new: list = field(default_factory=list)
    control_hashes: dict = field(default_factory=dict)
    workspace_path: str = None
    created: str = field(default_factory=now_iso)
    updated: str = field(default_factory=now_iso)
    unexpected: list = field(default_factory=list)
    # Perfil de lenguajes (lenguajes/perfiles.py): se fija al crear el
    # chat y no cambia. Un chat viejo sin el campo es "android".
    perfil: str = "android"
    # Momento en que se archivo (ISO UTC) o None si esta activo.
    archived_at: str = None
    # True mientras el titulo es el provisional y espera el titulo
    # automatico (titulo.py); renombrar a mano o recibir el titulo lo
    # pone en False. Chats viejos sin el campo: False.
    title_auto: bool = False

    @property
    def archived(self) -> bool:
        return self.status == STATUS_ARCHIVED

    def archive(self, at: str = None) -> None:
        """Archiva el chat (solo lectura); at es el momento ISO."""
        self.status = STATUS_ARCHIVED
        self.archived_at = at or now_iso()

    def unarchive(self) -> None:
        """Vuelve a activo; quien guarda actualiza `updated`."""
        self.status = STATUS_ACTIVE
        self.archived_at = None

    def to_json(self) -> str:
        """Serializa el chat; ida y vuelta sin perdida (10, seccion 2)."""
        return json.dumps(
            {
                "version": CHAT_VERSION,
                "id": self.id,
                "title": self.title,
                "title_auto": bool(self.title_auto),
                "goal": self.goal,
                "mode": self.mode,
                "perfil": self.perfil,
                "status": self.status,
                "archived_at": self.archived_at,
                "terms": list(self.terms),
                "mapping": json.loads(self.mapping.to_json()),
                "blocks": [
                    {
                        "block_id": block.block_id,
                        "filename_real": block.filename_real,
                        "label": block.label,
                        "file_alias": block.file_alias,
                        "is_new": block.is_new,
                        "deleted": block.deleted,
                        "versions": [
                            {
                                "n": version.n,
                                "origin": version.origin,
                                "obf_text": version.obf_text,
                                "turn": version.turn,
                            }
                            for version in block.versions
                        ],
                    }
                    for block in self.blocks
                ],
                "turns": [
                    {
                        "n": turn.n,
                        "role": turn.role,
                        "text": turn.text,
                        "at": turn.at,
                        "meta": dict(turn.meta),
                    }
                    for turn in self.turns
                ],
                "pending_requests": list(self.pending_requests),
                "resolved_new": list(self.resolved_new),
                "control_hashes": dict(self.control_hashes),
                "workspace_path": self.workspace_path,
                "created": self.created,
                "updated": self.updated,
                "unexpected": list(self.unexpected),
            },
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
        )

    @classmethod
    def from_json(cls, text: str) -> "Chat":
        """Carga un chat; ChatError si el JSON o el mapa estan rotos."""
        try:
            data = json.loads(text)
        except ValueError as error:
            raise ChatError("chat corrupto: JSON invalido") from error
        if not isinstance(data, dict):
            raise ChatError("chat corrupto: JSON invalido")
        try:
            mapping = Mapping.from_json(json.dumps(data.get("mapping", {})))
        except (ValueError, TypeError, KeyError) as error:
            raise ChatError("chat corrupto: mapa invalido") from error
        blocks = []
        for item in data.get("blocks", []):
            versions = [
                BlockVersion(
                    n=int(version.get("n", 0)),
                    origin=str(version.get("origin", "humano")),
                    obf_text=str(version.get("obf_text", "")),
                    turn=int(version.get("turn", 0)),
                )
                for version in item.get("versions", [])
            ]
            blocks.append(
                BlockRecord(
                    block_id=str(item.get("block_id", "")),
                    filename_real=str(item.get("filename_real", "")),
                    label=str(item.get("label", "")),
                    file_alias=str(item.get("file_alias", "")),
                    is_new=bool(item.get("is_new", False)),
                    deleted=bool(item.get("deleted", False)),
                    versions=versions,
                )
            )
        turns = [
            Turn(
                n=int(item.get("n", 0)),
                role=str(item.get("role", "mensaje")),
                text=str(item.get("text", "")),
                at=str(item.get("at", "")),
                meta=dict(item.get("meta", {})),
            )
            for item in data.get("turns", [])
        ]
        workspace = data.get("workspace_path")
        updated = str(data.get("updated", now_iso()))
        status, archived_at = _migrate_status(data, updated)
        return cls(
            id=str(data.get("id", "")),
            title=str(data.get("title", "")),
            title_auto=data.get("title_auto") is True,
            goal=str(data.get("goal", "")),
            mode=str(data.get("mode", "carpeta")),
            perfil=str(data.get("perfil") or "android"),
            status=status,
            archived_at=archived_at,
            terms=[str(term) for term in data.get("terms", [])],
            mapping=mapping,
            blocks=blocks,
            turns=turns,
            pending_requests=[str(x) for x in data.get("pending_requests", [])],
            resolved_new=[str(x) for x in data.get("resolved_new", [])],
            control_hashes=dict(data.get("control_hashes", {})),
            workspace_path=str(workspace) if workspace else None,
            created=str(data.get("created", now_iso())),
            updated=updated,
            unexpected=[str(x) for x in data.get("unexpected", [])],
        )


def _migrate_status(data: dict, updated: str):
    """(status, archived_at) actuales desde el JSON, migrando los viejos.

    "abierto" -> activo y "cerrado" -> archivado; un archivado sin fecha
    toma `updated`. Un estado desconocido queda activo.
    """
    raw = str(data.get("status") or STATUS_ACTIVE)
    status = LEGACY_STATUS.get(raw, raw)
    if status != STATUS_ARCHIVED:
        return STATUS_ACTIVE, None
    archived_at = data.get("archived_at")
    return STATUS_ARCHIVED, str(archived_at) if archived_at else updated


def _parse_time(text: str):
    """datetime UTC desde TIME_FORMAT; ValueError si no se puede."""
    return datetime.strptime(str(text), TIME_FORMAT).replace(tzinfo=timezone.utc)


def validate_id(chat_id: str) -> str:
    """Valida el formato del id (10, seccion 3); ChatError si no."""
    if not isinstance(chat_id, str) or not re.match(CHAT_ID_RE, chat_id):
        raise ChatError("id de chat invalido")
    return chat_id


class ChatStore:
    """Guarda un JSON por chat en home/chats (10, seccion 3)."""

    def __init__(self, home):
        """home es CODEVEIL_HOME (ruta o Path)."""
        self.home = str(home)
        self.chats_dir = os.path.join(self.home, "chats")

    def _chat_path(self, chat_id: str) -> str:
        """Ruta del JSON de un chat, con el id validado."""
        return os.path.join(self.chats_dir, validate_id(chat_id) + ".json")

    def create(self, title: str, goal: str, mode: str, terms=(), perfil=None) -> Chat:
        """Crea un chat nuevo (sin guardar); el id lleva sufijo aleatorio.

        perfil: id del registro de perfiles (None: el por defecto); uno
        desconocido es ChatError.
        """
        from .lenguajes import perfiles

        if mode not in MODES:
            raise ChatError("modo de chat invalido")
        elegido = perfiles.defecto() if perfil is None else perfiles.por_id_perfil(perfil)
        if elegido is None:
            raise ChatError("perfil de chat invalido")
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        chat_id = "%s-%s" % (stamp, uuid.uuid4().hex[:4])
        return Chat(
            id=chat_id,
            title=title or "",
            goal=goal or "",
            mode=mode,
            status=STATUS_ACTIVE,
            terms=[str(term) for term in (terms or [])],
            mapping=Mapping(),
            perfil=elegido.id,
        )

    def save(self, chat: Chat, touch: bool = True) -> None:
        """Guarda el chat con escritura atomica (10, seccion 3).

        touch=True marca actividad (`updated`); el mantenimiento guarda
        con touch=False para no mover la ultima actividad.
        """
        if touch:
            chat.updated = now_iso()
        os.makedirs(self.chats_dir, exist_ok=True)
        atomic_write_text(self._chat_path(chat.id), chat.to_json(), restricted=True)

    def load(self, chat_id: str) -> Chat:
        """Carga un chat por id; ChatError si no existe o esta roto."""
        path = self._chat_path(chat_id)
        try:
            with open(path, "r", encoding="utf-8") as handle:
                text = handle.read()
        except OSError as error:
            raise ChatError("chat inexistente") from error
        chat = Chat.from_json(text)
        if chat.id != chat_id:
            raise ChatError("chat corrupto")
        return chat

    def list(self) -> list:
        """Lista resumida: sin codigo, sin mapa y sin nombres (10, 3)."""
        items = []
        for chat in self._iter_chats():
            items.append(
                {
                    "id": chat.id,
                    "title": chat.title,
                    "title_auto": bool(chat.title_auto),
                    "mode": chat.mode,
                    "perfil": chat.perfil,
                    "status": chat.status,
                    "archived_at": chat.archived_at,
                    "updated": chat.updated,
                    "n_turns": len(chat.turns),
                    "n_blocks": len(chat.blocks),
                }
            )
        return items

    def delete(self, chat_id: str) -> list:
        """Borra el JSON y la carpeta de trabajo (10, seccion 3).

        La carpeta solo se borra si contiene el marcador con el mismo
        id; si no, se conserva y se avisa. Devuelve los avisos.
        """
        path = self._chat_path(chat_id)
        if not os.path.isfile(path):
            raise ChatError("chat inexistente")
        try:
            with open(path, "r", encoding="utf-8") as handle:
                chat = Chat.from_json(handle.read())
        except (OSError, ChatError):
            chat = None
        os.remove(path)
        warnings = []
        if chat is not None and chat.workspace_path:
            warnings.extend(self._delete_workspace(str(chat_id), chat.workspace_path))
        return warnings

    def _delete_workspace(self, chat_id: str, workspace_path: str) -> list:
        """Borra la carpeta solo si el marcador lleva el mismo id."""
        marker_id = None
        for nombre in (MARKER_NAME, LEGACY_MARKER_NAME):
            try:
                with open(os.path.join(workspace_path, nombre), "r",
                          encoding="utf-8") as handle:
                    marker_id = handle.read().strip()
                break
            except OSError:
                continue
        if marker_id == chat_id:
            shutil.rmtree(workspace_path, ignore_errors=True)
            return []
        return [
            "aviso: la carpeta de trabajo no tiene el marcador de este chat;"
            " no se borro"
        ]

    def _iter_chats(self):
        """Chats cargables de la carpeta (los rotos se saltan)."""
        if not os.path.isdir(self.chats_dir):
            return
        for name in sorted(os.listdir(self.chats_dir)):
            if not name.endswith(".json"):
                continue
            try:
                yield self.load(validate_id(name[: -len(".json")]))
            except ChatError:
                continue

    def maintain(self, archive_days: int, delete_days: int, now=None) -> dict:
        """Mantenimiento (10, seccion 3): archiva los activos sin
        actividad (`updated`) hace mas de archive_days y borra (con
        delete, que respeta el marcador de la carpeta) los archivados
        hace mas de delete_days. now: datetime UTC (pruebas).
        Devuelve {"archived": [ids], "deleted": [ids]}."""
        now = now or datetime.now(timezone.utc)
        archive_limit = now - timedelta(days=archive_days)
        delete_limit = now - timedelta(days=delete_days)
        result = {"archived": [], "deleted": []}
        for chat in list(self._iter_chats()):
            try:
                if chat.archived:
                    if _parse_time(chat.archived_at) < delete_limit:
                        self.delete(chat.id)
                        result["deleted"].append(chat.id)
                elif _parse_time(chat.updated) < archive_limit:
                    chat.archive(now.strftime(TIME_FORMAT))
                    self.save(chat, touch=False)
                    result["archived"].append(chat.id)
            except (ChatError, ValueError, OSError):
                continue
        return result


def _is_inside(path: str, folder: str) -> bool:
    """True si path esta dentro de folder o es la misma carpeta."""
    try:
        common = os.path.commonpath([path, folder])
    except ValueError:
        return False
    return common == folder


def _inside_repo(path: str) -> bool:
    """True si la ruta o algun antepasado contiene un directorio .git."""
    current = os.path.abspath(path)
    while True:
        if os.path.isdir(os.path.join(current, ".git")):
            return True
        parent = os.path.dirname(current)
        if parent == current:
            return False
        current = parent


def check_paths(home, workspace_root, ai_root=None) -> list:
    """Valida la disposicion de carpetas (10, seccion 3).

    Rechaza con ChatError: workspace_root dentro de CODEVEIL_HOME o al
    reves, workspace_root igual al directorio personal o a la raiz del
    sistema, CODEVEIL_HOME dentro de ai_root (si esta definido) y
    cualquiera de los dos dentro de una carpeta con .git. Los casos de
    solo aviso (workspace_root fuera de ai_root) se devuelven.
    """
    warnings = []
    home_path = os.path.abspath(os.path.expanduser(str(home)))
    workspace = os.path.abspath(os.path.expanduser(str(workspace_root)))
    if _is_inside(workspace, home_path) or _is_inside(home_path, workspace):
        raise ChatError(
            "la carpeta de trabajo y CODEVEIL_HOME no pueden anidarse"
        )
    personal = os.path.abspath(os.path.expanduser("~"))
    if workspace == personal or workspace == os.path.abspath(os.sep):
        raise ChatError(
            "la carpeta de trabajo no puede ser el directorio personal"
            " ni la raiz del sistema"
        )
    if home_path == os.path.abspath(os.sep):
        raise ChatError("CODEVEIL_HOME no puede ser la raiz del sistema")
    if ai_root:
        ia_path = os.path.abspath(os.path.expanduser(str(ai_root)))
        if _is_inside(home_path, ia_path):
            raise ChatError("CODEVEIL_HOME no puede quedar dentro de ai_root")
        if not _is_inside(workspace, ia_path):
            warnings.append("aviso: la carpeta de trabajo queda fuera de ai_root")
    for path in (workspace, home_path):
        if _inside_repo(path):
            raise ChatError(
                "las carpetas no pueden quedar dentro de un repositorio"
                " con .git"
            )
    return warnings
