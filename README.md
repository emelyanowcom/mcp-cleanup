# mcp-cleanup — Аудит и очистка Claude

Скилл для полной диагностики того, что замедляет запуск и работу Claude Code. Анализирует четыре категории, показывает нагрузку каждого элемента и удаляет только после явного разрешения.

---

## Когда использовать

- Claude медленно запускает сессии
- Хочешь узнать, какие MCP-серверы установлены и насколько они тяжёлые
- Накопилось много старых транскриптов или todos
- Просто хочешь навести порядок

**Фразы-триггеры:** "почисти Claude", "Claude медленно запускается", "какие MCP у меня стоят", "убери неиспользуемые серверы", "почисти транскрипты", "удали старые сессии".

---

## Что анализирует

### 🔌 MCP-серверы
Читает `~/Library/Application Support/Claude/claude_desktop_config.json`.

Оценка нагрузки по типу команды запуска:

| Тип | Нагрузка | Причина |
|-----|----------|---------|
| `npx @latest` | 🔴 высокая | Обращение к npm-registry при каждом старте (5–15 сек) |
| `npx` без `@latest` | 🟡 средняя | Запуск Node.js (~1–2 сек) |
| `node <path>` | 🟡 средняя | Запуск Node.js |
| прямой бинарник | 🟢 низкая | Мгновенный старт |

### 📄 Транскрипты сессий
Читает `~/.claude/projects/**/*.jsonl`.

| Критерий | Нагрузка |
|----------|----------|
| >10 MB или >60 дней | 🔴 высокая |
| >2 MB или >30 дней | 🟡 средняя |
| меньше и свежее | 🟢 низкая |

> ⚠️ Транскрипты нужны для `/resume`. Перед удалением скилл предупреждает об этом.

### ✅ Todos
Читает `~/.claude/todos/`. Показывает сколько файлов и сколько из них старше 30 дней.

### 🗂 Прочее
- **Telemetry** (`~/.claude/telemetry/`) — накопившиеся логи
- **Shell-snapshots** (`~/.claude/shell-snapshots/`) — снапшоты окружения

---

## Как работает

1. Запускает `scripts/audit.py` и получает JSON со всеми данными
2. Показывает таблицы по каждой категории с оценками 🔴🟡🟢
3. Спрашивает, что удалить
4. **Ждёт явного ответа** — сам ничего не трогает
5. Перед удалением MCP-конфига создаёт бэкап с датой

---

## Структура

```
mcp-cleanup/
├── SKILL.md              — инструкции для Claude
├── README.md             — этот файл
├── scripts/
│   ├── audit.py          — основной скрипт аудита и удаления
│   └── analyze_mcp.py    — старый скрипт (только MCP, оставлен для совместимости)
└── evals/
    └── evals.json        — тест-кейсы
```

---

## Скрипт напрямую (без скилла)

```bash
# Полный аудит
python3 ~/.claude/skills/mcp-cleanup/scripts/audit.py

# Только одна секция
python3 ~/.claude/skills/mcp-cleanup/scripts/audit.py --section mcp
python3 ~/.claude/skills/mcp-cleanup/scripts/audit.py --section transcripts
python3 ~/.claude/skills/mcp-cleanup/scripts/audit.py --section todos
python3 ~/.claude/skills/mcp-cleanup/scripts/audit.py --section other

# Удаление
python3 audit.py --delete-mcp server1 server2
python3 audit.py --delete-transcripts /path/to/file.jsonl
python3 audit.py --delete-todos          # старше 30 дней
python3 audit.py --delete-telemetry
python3 audit.py --delete-snapshots
```

---

## English summary

**mcp-cleanup** — a Claude Code skill that audits and cleans up what slows down Claude's startup and performance: MCP servers, session transcripts, todos, and telemetry. Shows a load assessment table (🔴 high / 🟡 medium / 🟢 low) and only deletes items after explicit user confirmation. Backs up MCP config before any changes.
