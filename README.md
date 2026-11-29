# agent-content-factory

Набор скиллов, который превращает ИИ-агента в контент-фабрику: рекламные ролики, видеоэксплейнеры по интерфейсу продукта и серии карточек для соцсетей — с раундами согласования, журналом решений и проверками перед сдачей.

Главная идея: фабрику делает не модель, а процесс. Агент сначала готовит варианты (герои, типографика, фоны, музыка, голос), человек выбирает и правит, и только после согласования агент собирает финальный продукт — детерминированно, с автоматическими проверками.

> Статус: ранняя версия. Процесс проверен на реальных проектах; скрипты в этом виде проверены на тестовых данных. Ошибки и предложения — в Issues.

## Что внутри

Четыре скилла в формате Agent Skills (папка = скилл, внутри `SKILL.md` с полями `name` и `description`). Подходят для агентов, которые поддерживают этот формат (например, Claude Code). Другим агентам `SKILL.md` можно подать как системную инструкцию.

| Скилл | Для чего |
|---|---|
| `production-pipeline` | Каркас: бриф → варианты → доска ревью → раунды правок → сборка → мастер. Шаблоны брифа и журнала, правила, общие скрипты звука, субтитров и проверок |
| `promo-video` | Рекламный ролик с героями, генеративным футажем, титрами и музыкой + вертикаль 9:16 |
| `ui-explainer-video` | Обучающий ролик по интерфейсу: озвучка, экраны из вёрстки, композитор `seek(t)`, главы, субтитры |
| `social-card-series` | Серия карточек 1:1 и 9:16 с 3D-объектами или типографикой |

Ставьте все четыре папки рядом: типовые скиллы ссылаются на `production-pipeline/scripts` и `production-pipeline/references`.

Всё фирменное — логотип, цвета, шрифты, голос, тон — задаётся в брифе проекта (`production-pipeline/templates/brief.md`), а не в скиллах. Поэтому один и тот же набор подходит любому бренду.

## Установка

Для Claude Code — скопируйте папки в `~/.claude/skills/` (или в `.claude/skills/` проекта):

```bash
git clone https://github.com/alvec7/agent-content-factory.git
cp -r agent-content-factory/{production-pipeline,promo-video,ui-explainer-video,social-card-series} ~/.claude/skills/
```

Зависимости:

- `ffmpeg` / `ffprobe` 6+
- Python 3 с `numpy` и `Pillow`
- Node.js 18+ и `playwright` с Chromium (`npm i playwright && npx playwright install chromium`)
- генераторы изображений, видео, речи и музыки — любые, доступные вашему агенту (MCP или API); скиллы не привязаны к провайдеру

## Скрипты

| Скрипт | Что делает |
|---|---|
| `production-pipeline/scripts/mix.py` | сведение голоса и музыки: дакинг, статическое усиление до целевого LUFS, лимитер |
| `production-pipeline/scripts/subs_align.py` | субтитры по утверждённому тексту, тайминг по паузам голоса (SRT и VTT) |
| `production-pipeline/scripts/subs_off.py` | выключает субтитры «по умолчанию» в MP4/MOV |
| `production-pipeline/scripts/check_edges.py` | ищет линии и полосы по краям кадров готового видео |
| `production-pipeline/scripts/loudness.sh` | отчёт по громкости, кодекам и цветовой разметке |
| `ui-explainer-video/scripts/timeline.py` | таймлайн ролика из длительностей реплик озвучки |
| `ui-explainer-video/scripts/render.js` | покадровый рендер композитора через Playwright |
| `ui-explainer-video/scripts/capture_page.js` | снимает страницу продукта как DOM + CSS |
| `social-card-series/scripts/bbox.py` | рамка содержимого сгенерированных объектов |
| `social-card-series/scripts/render_cards.js` | рендер серии карточек и обзорных листов |

У каждого скрипта есть справка: `python3 <script>.py --help` или комментарий в начале файла.

## Быстрая проверка

```bash
# тестовый «голос» и музыка
ffmpeg -f lavfi -i "sine=f=220:d=12" vo.wav
ffmpeg -f lavfi -i "sine=f=440:d=20" music.mp3

# сведение до −16 LUFS с громкой музыкой на пэкшоте
python3 production-pipeline/scripts/mix.py --voice vo.wav --music music.mp3 \
    --duration 12 --packshot 10 --target -16 --out mix.wav
```

## Лицензия

MIT — см. [LICENSE](LICENSE).
