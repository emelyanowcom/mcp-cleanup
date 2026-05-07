#!/usr/bin/env python3
"""
audit.py — полный аудит Claude: MCP-серверы, транскрипты, todos и прочее.

Использование:
  python3 audit.py                          # полный анализ всего
  python3 audit.py --section mcp            # только MCP-серверы
  python3 audit.py --section transcripts    # только транскрипты
  python3 audit.py --section todos          # только todos
  python3 audit.py --section other          # прочее (telemetry, snapshots)

  python3 audit.py --delete-mcp s1 s2       # удалить MCP-серверы
  python3 audit.py --delete-transcripts f1  # удалить файлы транскриптов (полные пути)
  python3 audit.py --delete-todos           # удалить все todos старше 30 дней
  python3 audit.py --delete-telemetry       # очистить telemetry
  python3 audit.py --delete-snapshots       # очистить shell-snapshots
"""

import json
import sys
import os
import shutil
from pathlib import Path
from datetime import datetime, timedelta

# ── Пути ──────────────────────────────────────────────────────────────────────
CLAUDE_DIR       = Path.home() / ".claude"
DESKTOP_CONFIG   = Path.home() / "Library" / "Application Support" / "Claude" / "claude_desktop_config.json"
PROJECTS_DIR     = CLAUDE_DIR / "projects"
TODOS_DIR        = CLAUDE_DIR / "todos"
TELEMETRY_DIR    = CLAUDE_DIR / "telemetry"
SNAPSHOTS_DIR    = CLAUDE_DIR / "shell-snapshots"

MONTHS_RU = ["янв", "фев", "мар", "апр", "май", "июн",
             "июл", "авг", "сен", "окт", "ноя", "дек"]


def fmt_date(ts: float) -> str:
    d = datetime.fromtimestamp(ts)
    return f"{d.day} {MONTHS_RU[d.month - 1]} {d.year}"


def fmt_size(size_bytes: int) -> str:
    if size_bytes >= 1024 * 1024:
        return f"{size_bytes / 1024 / 1024:.1f} MB"
    elif size_bytes >= 1024:
        return f"{size_bytes / 1024:.0f} KB"
    return f"{size_bytes} B"


def days_ago(ts: float) -> int:
    return (datetime.now() - datetime.fromtimestamp(ts)).days


def load_json(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        with open(path) as f:
            return json.load(f)
    except Exception:
        return {}


# ── MCP-серверы ───────────────────────────────────────────────────────────────

def assess_mcp_load(command: str, args: list) -> dict:
    cmd = command.strip()
    all_args = " ".join(args)
    if cmd == "npx":
        if "@latest" in all_args:
            return {"level": "red",    "emoji": "🔴", "label": "высокая",
                    "reason": "npx @latest — обращение к npm-registry при каждом старте (5–15 сек)"}
        return     {"level": "yellow", "emoji": "🟡", "label": "средняя",
                    "reason": "npx — кеш npm, но запуск Node.js при каждой сессии (~1–2 сек)"}
    if cmd == "node":
        return     {"level": "yellow", "emoji": "🟡", "label": "средняя",
                    "reason": "node <script> — запуск Node.js при каждой сессии"}
    return         {"level": "green",  "emoji": "🟢", "label": "низкая",
                    "reason": "прямой бинарник — мгновенный старт"}


def audit_mcp() -> dict:
    config = load_json(DESKTOP_CONFIG)
    mcp_servers = config.get("mcpServers", {})
    config_mtime = DESKTOP_CONFIG.stat().st_mtime if DESKTOP_CONFIG.exists() else None

    servers = []
    for name, cfg in mcp_servers.items():
        command = cfg.get("command", "")
        args    = cfg.get("args", [])
        load    = assess_mcp_load(command, args)
        short_cmd = f"{command} {args[0]}" if args else command
        if len(short_cmd) > 52:
            short_cmd = short_cmd[:49] + "..."
        servers.append({
            "name": name,
            "command": command,
            "args": args,
            "short_cmd": short_cmd,
            "load": load,
            "added": fmt_date(config_mtime) if config_mtime else "неизвестно",
        })

    order = {"red": 0, "yellow": 1, "green": 2}
    servers.sort(key=lambda s: order.get(s["load"]["level"], 3))

    return {
        "servers": servers,
        "summary": {
            "total":  len(servers),
            "red":    sum(1 for s in servers if s["load"]["level"] == "red"),
            "yellow": sum(1 for s in servers if s["load"]["level"] == "yellow"),
            "green":  sum(1 for s in servers if s["load"]["level"] == "green"),
        }
    }


def delete_mcp(names: list[str]) -> dict:
    config = load_json(DESKTOP_CONFIG)
    mcp = config.get("mcpServers", {})
    unknown = [n for n in names if n not in mcp]
    if unknown:
        return {"success": False,
                "error": f"Не найдены: {', '.join(unknown)}. Доступны: {', '.join(mcp.keys())}"}
    backup = str(DESKTOP_CONFIG) + f".backup_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    shutil.copy2(DESKTOP_CONFIG, backup)
    for n in names:
        del config["mcpServers"][n]
    with open(DESKTOP_CONFIG, "w") as f:
        json.dump(config, f, indent=2, ensure_ascii=False)
    return {"success": True, "deleted": names, "backup": backup,
            "remaining": list(config["mcpServers"].keys())}


# ── Транскрипты ───────────────────────────────────────────────────────────────

def assess_transcript_load(size_bytes: int, age_days: int) -> dict:
    if size_bytes >= 10 * 1024 * 1024 or age_days >= 60:
        return {"level": "red",    "emoji": "🔴", "label": "высокая",
                "reason": "большой или очень старый файл — замедляет сканирование истории"}
    if size_bytes >= 2 * 1024 * 1024 or age_days >= 30:
        return {"level": "yellow", "emoji": "🟡", "label": "средняя",
                "reason": "заметный размер или возраст — умеренная нагрузка"}
    return     {"level": "green",  "emoji": "🟢", "label": "низкая",
                "reason": "свежий и небольшой файл"}


def audit_transcripts(min_size_mb: float = 0.5) -> dict:
    """Показываем все .jsonl файлы крупнее min_size_mb МБ."""
    if not PROJECTS_DIR.exists():
        return {"files": [], "summary": {"total_size": 0, "count": 0}}

    files = []
    min_bytes = int(min_size_mb * 1024 * 1024)

    for f in PROJECTS_DIR.rglob("*.jsonl"):
        try:
            st   = f.stat()
            size = st.st_size
            mtime = st.st_mtime
            if size < min_bytes:
                continue
            age   = days_ago(mtime)
            load  = assess_transcript_load(size, age)
            # Красивое относительное имя: project/file.jsonl
            try:
                rel = f.relative_to(PROJECTS_DIR)
                parts = rel.parts
                # Декодируем закодированный путь проекта для читаемости
                project_part = parts[0].replace("-Users-johndoe-", "~/").replace("-", "/")
                display = f"{project_part} / {'/'.join(parts[1:])}" if len(parts) > 1 else str(rel)
            except Exception:
                display = str(f)
            files.append({
                "path": str(f),
                "display": display,
                "size": size,
                "size_fmt": fmt_size(size),
                "age_days": age,
                "modified": fmt_date(mtime),
                "load": load,
            })
        except Exception:
            continue

    files.sort(key=lambda x: (-{"red": 2, "yellow": 1, "green": 0}.get(x["load"]["level"], 0),
                               -x["size"]))
    total_size = sum(f["size"] for f in files)

    return {
        "files": files,
        "summary": {
            "count":      len(files),
            "total_size": fmt_size(total_size),
            "red":    sum(1 for f in files if f["load"]["level"] == "red"),
            "yellow": sum(1 for f in files if f["load"]["level"] == "yellow"),
            "green":  sum(1 for f in files if f["load"]["level"] == "green"),
        }
    }


def delete_transcripts(paths: list[str]) -> dict:
    deleted, failed = [], []
    for p in paths:
        try:
            Path(p).unlink()
            deleted.append(p)
        except Exception as e:
            failed.append({"path": p, "error": str(e)})
    return {"success": len(failed) == 0, "deleted": deleted, "failed": failed}


# ── Todos ─────────────────────────────────────────────────────────────────────

def audit_todos() -> dict:
    if not TODOS_DIR.exists():
        return {"summary": {"total": 0, "stale": 0, "stale_days": 30}}

    files = list(TODOS_DIR.iterdir())
    total = len(files)
    stale = [f for f in files if days_ago(f.stat().st_mtime) >= 30]

    if total == 0:
        level = "green"
    elif len(stale) == total:
        level = "red"
    elif len(stale) > total * 0.5:
        level = "yellow"
    else:
        level = "green"

    emojis = {"red": "🔴", "yellow": "🟡", "green": "🟢"}

    return {
        "dir": str(TODOS_DIR),
        "load": {
            "level": level,
            "emoji": emojis[level],
            "label": {"red": "высокая", "yellow": "средняя", "green": "низкая"}[level],
            "reason": f"{len(stale)} из {total} файлов старше 30 дней"
        },
        "summary": {
            "total":      total,
            "stale":      len(stale),
            "stale_days": 30,
        }
    }


def delete_todos(older_than_days: int = 30) -> dict:
    if not TODOS_DIR.exists():
        return {"success": True, "deleted": 0}
    deleted = 0
    for f in TODOS_DIR.iterdir():
        if days_ago(f.stat().st_mtime) >= older_than_days:
            f.unlink()
            deleted += 1
    return {"success": True, "deleted": deleted}


# ── Прочее (telemetry, shell-snapshots) ───────────────────────────────────────

def audit_other() -> dict:
    result = {}

    # Telemetry
    if TELEMETRY_DIR.exists():
        tel_files = list(TELEMETRY_DIR.iterdir())
        tel_size  = sum(f.stat().st_size for f in tel_files if f.is_file())
        result["telemetry"] = {
            "dir": str(TELEMETRY_DIR),
            "count": len(tel_files),
            "size_fmt": fmt_size(tel_size),
            "load": {
                "level": "yellow" if len(tel_files) > 20 else "green",
                "emoji": "🟡" if len(tel_files) > 20 else "🟢",
                "label": "средняя" if len(tel_files) > 20 else "низкая",
                "reason": f"{len(tel_files)} файлов логов — не влияет на запуск, но захламляет"
            }
        }

    # Shell snapshots
    if SNAPSHOTS_DIR.exists():
        snap_files = list(SNAPSHOTS_DIR.iterdir())
        snap_size  = sum(f.stat().st_size for f in snap_files if f.is_file())
        result["snapshots"] = {
            "dir": str(SNAPSHOTS_DIR),
            "count": len(snap_files),
            "size_fmt": fmt_size(snap_size),
            "load": {
                "level": "green",
                "emoji": "🟢",
                "label": "низкая",
                "reason": "shell-снапшоты — малый объём, не влияют на запуск"
            }
        }

    return result


def delete_telemetry() -> dict:
    if not TELEMETRY_DIR.exists():
        return {"success": True, "deleted": 0}
    deleted = 0
    for f in TELEMETRY_DIR.iterdir():
        if f.is_file():
            f.unlink()
            deleted += 1
    return {"success": True, "deleted": deleted}


def delete_snapshots() -> dict:
    if not SNAPSHOTS_DIR.exists():
        return {"success": True, "deleted": 0}
    deleted = 0
    for f in SNAPSHOTS_DIR.iterdir():
        if f.is_file():
            f.unlink()
            deleted += 1
    return {"success": True, "deleted": deleted}


# ── main ──────────────────────────────────────────────────────────────────────

def main():
    args = sys.argv[1:]

    # Команды удаления
    if "--delete-mcp" in args:
        idx   = args.index("--delete-mcp")
        names = args[idx + 1:]
        print(json.dumps(delete_mcp(names), ensure_ascii=False, indent=2))
        return

    if "--delete-transcripts" in args:
        idx   = args.index("--delete-transcripts")
        paths = args[idx + 1:]
        print(json.dumps(delete_transcripts(paths), ensure_ascii=False, indent=2))
        return

    if "--delete-todos" in args:
        days = 30
        if len(args) > args.index("--delete-todos") + 1:
            try:
                days = int(args[args.index("--delete-todos") + 1])
            except ValueError:
                pass
        print(json.dumps(delete_todos(days), ensure_ascii=False, indent=2))
        return

    if "--delete-telemetry" in args:
        print(json.dumps(delete_telemetry(), ensure_ascii=False, indent=2))
        return

    if "--delete-snapshots" in args:
        print(json.dumps(delete_snapshots(), ensure_ascii=False, indent=2))
        return

    # Анализ
    section = None
    if "--section" in args:
        idx     = args.index("--section")
        section = args[idx + 1] if idx + 1 < len(args) else None

    if section == "mcp":
        print(json.dumps(audit_mcp(), ensure_ascii=False, indent=2))
    elif section == "transcripts":
        print(json.dumps(audit_transcripts(), ensure_ascii=False, indent=2))
    elif section == "todos":
        print(json.dumps(audit_todos(), ensure_ascii=False, indent=2))
    elif section == "other":
        print(json.dumps(audit_other(), ensure_ascii=False, indent=2))
    else:
        # Полный аудит
        result = {
            "mcp":         audit_mcp(),
            "transcripts": audit_transcripts(),
            "todos":       audit_todos(),
            "other":       audit_other(),
        }
        print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
