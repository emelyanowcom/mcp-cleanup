#!/usr/bin/env python3
"""
analyze_mcp.py — анализ и очистка MCP-серверов Claude.

Использование:
  python3 analyze_mcp.py              # показать анализ в JSON
  python3 analyze_mcp.py --delete s1 s2   # удалить серверы s1 и s2
"""

import json
import sys
import os
import shutil
from pathlib import Path
from datetime import datetime

CONFIG_PATH = Path.home() / "Library" / "Application Support" / "Claude" / "claude_desktop_config.json"
PLUGINS_PATH = Path.home() / ".claude" / "plugins" / "installed_plugins.json"


def load_json(path: Path) -> dict:
    if not path.exists():
        return {}
    with open(path) as f:
        return json.load(f)


def assess_load(command: str, args: list) -> dict:
    """
    Оценка нагрузки на запуск.
    Возвращает dict с ключами: level (red/yellow/green), label, reason
    """
    cmd = command.strip()
    all_args = " ".join(args)

    if cmd == "npx":
        if "@latest" in all_args:
            return {
                "level": "red",
                "emoji": "🔴",
                "label": "высокая",
                "reason": "npx @latest — каждый старт обращается к npm-registry (5–15 сек)"
            }
        else:
            return {
                "level": "yellow",
                "emoji": "🟡",
                "label": "средняя",
                "reason": "npx без @latest — использует кеш npm, но требует запуска Node.js"
            }
    elif cmd == "node":
        return {
            "level": "yellow",
            "emoji": "🟡",
            "label": "средняя",
            "reason": "node <script> — запуск Node.js при каждой сессии"
        }
    else:
        return {
            "level": "green",
            "emoji": "🟢",
            "label": "низкая",
            "reason": "прямой бинарник — мгновенный старт"
        }


def format_date(timestamp: float) -> str:
    dt = datetime.fromtimestamp(timestamp)
    months = ["янв", "фев", "мар", "апр", "май", "июн",
               "июл", "авг", "сен", "окт", "ноя", "дек"]
    return f"{dt.day} {months[dt.month - 1]} {dt.year}"


def analyze() -> dict:
    config = load_json(CONFIG_PATH)
    mcp_servers = config.get("mcpServers", {})

    config_mtime = CONFIG_PATH.stat().st_mtime if CONFIG_PATH.exists() else None

    servers = []
    for name, server_cfg in mcp_servers.items():
        command = server_cfg.get("command", "")
        args = server_cfg.get("args", [])
        load = assess_load(command, args)

        # Показываем укороченную команду для читаемости
        short_cmd = command
        if args:
            first_arg = args[0] if args else ""
            short_cmd = f"{command} {first_arg}"
            if len(short_cmd) > 50:
                short_cmd = short_cmd[:47] + "..."

        servers.append({
            "name": name,
            "command": command,
            "args": args,
            "short_cmd": short_cmd,
            "load": load,
            "config_date": format_date(config_mtime) if config_mtime else "неизвестно"
        })

    # Сортируем: сначала красные, потом жёлтые, потом зелёные
    order = {"red": 0, "yellow": 1, "green": 2}
    servers.sort(key=lambda s: order.get(s["load"]["level"], 3))

    return {
        "config_path": str(CONFIG_PATH),
        "servers": servers,
        "summary": {
            "total": len(servers),
            "red": sum(1 for s in servers if s["load"]["level"] == "red"),
            "yellow": sum(1 for s in servers if s["load"]["level"] == "yellow"),
            "green": sum(1 for s in servers if s["load"]["level"] == "green"),
        }
    }


def delete_servers(names_to_delete: list[str]) -> dict:
    config = load_json(CONFIG_PATH)
    mcp_servers = config.get("mcpServers", {})

    # Проверяем, что все запрошенные серверы существуют
    unknown = [n for n in names_to_delete if n not in mcp_servers]
    if unknown:
        return {
            "success": False,
            "error": f"Серверы не найдены: {', '.join(unknown)}. Доступные: {', '.join(mcp_servers.keys())}"
        }

    # Создаём резервную копию
    backup_path = str(CONFIG_PATH) + f".backup_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    shutil.copy2(CONFIG_PATH, backup_path)

    # Удаляем серверы
    for name in names_to_delete:
        del config["mcpServers"][name]

    # Записываем обновлённый конфиг
    with open(CONFIG_PATH, "w") as f:
        json.dump(config, f, indent=2, ensure_ascii=False)

    return {
        "success": True,
        "deleted": names_to_delete,
        "backup_path": backup_path,
        "remaining": list(config["mcpServers"].keys())
    }


def main():
    if "--delete" in sys.argv:
        idx = sys.argv.index("--delete")
        names = sys.argv[idx + 1:]
        if not names:
            print(json.dumps({"success": False, "error": "Не указаны имена серверов для удаления"}, ensure_ascii=False))
            sys.exit(1)
        result = delete_servers(names)
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        result = analyze()
        print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
