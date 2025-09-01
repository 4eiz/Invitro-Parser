# main.py
import os
import re
import sys
import time
import asyncio
import aiohttp
import pandas as pd
from lxml import html as lhtml

CITIES_FILE = "cities.txt"
INVITRO_URL = "https://www.invitro.ru/"

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
    "Accept-Language": "ru,en;q=0.9",
    "Referer": "https://www.google.com/"
}

# Параллельность и устойчивость
MAX_CONCURRENCY = 12   # сколько запросов одновременно
RETRIES = 3            # количество повторов
BACKOFF = 0.7          # базовая пауза между повторами (экспоненциальная)

class CityCollector:
    def __init__(self):
        self.targets: list[str] = []
        self.session: aiohttp.ClientSession | None = None
        self.sem = asyncio.Semaphore(MAX_CONCURRENCY)
        self.timing_city: dict[str, float] = {}
        self.total_analyses = 0

    # ---------- 1) города из файла ----------
    def get_cities_from_file(self):
        if not os.path.exists(CITIES_FILE):
            open(CITIES_FILE, "w", encoding="utf-8").close()
            print(f"Создан файл '{CITIES_FILE}'. Впишите туда города (по одному в строке) и запустите снова.")
            sys.exit(0)
        with open(CITIES_FILE, "r", encoding="utf-8") as f:
            self.targets = [line.strip() for line in f if line.strip()]

    # ---------- 2) базовая загрузка с ретраями ----------
    async def fetch_text(self, url: str) -> str:
        """GET с ретраями. 404 считаем валидным отсутствием, возвращаем пустую строку."""
        assert self.session is not None
        for attempt in range(1, RETRIES + 1):
            try:
                async with self.sem:
                    async with self.session.get(url, timeout=aiohttp.ClientTimeout(total=30)) as resp:
                        if resp.status == 404:
                            return ""
                        if resp.status >= 400:
                            raise aiohttp.ClientResponseError(
                                request_info=resp.request_info,
                                history=resp.history,
                                status=resp.status,
                                message=f"HTTP {resp.status}",
                                headers=resp.headers
                            )
                        return await resp.text()
            except Exception:
                if attempt == RETRIES:
                    raise
                await asyncio.sleep(BACKOFF * (2 ** (attempt - 1)))
        return ""

    # ---------- 3) список городов с главной ----------
    async def get_code_cities(self) -> list[tuple[str, str]]:
        html = await self.fetch_text(INVITRO_URL)
        tree = lhtml.fromstring(html) if html else lhtml.fromstring("<html/>")

        all_on_site: list[tuple[str, str]] = []
        for a in tree.xpath("//a[contains(@class,'select-basket-city-item')][@data-code]"):
            name = (a.text_content() or "").strip()
            code = a.get("data-code")
            if name and code:
                all_on_site.append((name, code))

        if not self.targets:
            print("Файл городов пуст — возьму все города:")
            for name, code in all_on_site:
                print(f"- {name} ({code})")
            return all_on_site

        print("Найденные города:")
        found, missing = [], []
        low = {n.lower(): (n, c) for n, c in all_on_site}
        for t in self.targets:
            row = low.get(t.lower())
            if row:
                found.append(row)
                print(f"- {row[0]} ({row[1]})")
            else:
                missing.append(t)
        if missing:
            print("\nНе найдены:")
            for m in missing:
                print(f"- {m}")
        return found

    # ---------- 4) меню слева: категории/подкатегории ----------
    def _abs_url(self, href: str) -> str:
        href = href or ""
        if href.startswith("http"):
            return href
        return INVITRO_URL.rstrip("/") + "/" + href.lstrip("/")

    async def parse_categories(self, city_code: str) -> list[dict]:
        """[{category, subcategory, id, url, sub_url}]"""
        url = f"https://www.invitro.ru/analizes/for-doctors/{city_code}/"
        html = await self.fetch_text(url)
        if not html:
            return []
        tree = lhtml.fromstring(html)

        out: list[dict] = []
        for cat in tree.xpath("//div[contains(@class,'side-bar-second')]"):
            cat_a = cat.xpath(".//a[contains(@class,'side-bar-second__link')]")
            if not cat_a:
                continue
            cat_name = (cat_a[0].text_content() or "").strip()

            subs = cat.xpath(".//a[contains(@class,'side-bar-third__items') or contains(@class,'side-bar-third__link')]")
            for sub in subs:
                sub_name = (sub.text_content() or "").strip()
                href = sub.get("href") or ""
                sub_id = href.strip("/").split("/")[-1] if href else None
                if sub_name and sub_id:
                    out.append({
                        "category": cat_name,
                        "subcategory": sub_name,
                        "id": sub_id,
                        "url": href,
                        "sub_url": self._abs_url(href)
                    })
        return out

    # ---------- 5) карточки анализов ----------
    @staticmethod
    def _only_digits(s: str | None):
        if not s:
            return None
        s2 = re.sub(r"[^\d]", "", s)
        return s2 or None

    async def parse_analyzes(self, sub_url: str) -> dict:
        """{'Название анализа': {'invitro','mz_code','term','price'}}"""
        html = await self.fetch_text(sub_url)
        if not html:
            return {}
        tree = lhtml.fromstring(html)

        tmp: dict[tuple[str, str | None], dict] = {}

        items = tree.xpath("//div[contains(@class,'analyzes-item')][.//div[contains(@class,'analyzes-item__title')]]")
        for it in items:
            title = it.xpath("normalize-space(.//div[contains(@class,'analyzes-item__title')]//a)")
            if not title:
                continue

            href = it.xpath("string(.//div[contains(@class,'analyzes-item__title')]//a/@href)") or ""
            analysis_id = href.strip("/").split("/")[-1] if href else None
            key = (title, analysis_id)

            # № (внутренний)
            num_text = it.xpath("normalize-space(.//div[contains(@class,'analyzes-item__head--number')]//span)")
            invitro_code = num_text.replace("№", "").strip() if num_text else None

            # Код МЗ РФ (ищем паттерн вида A09.05.010)
            mz_text = it.xpath("string(.//div[contains(@class,'analyzes-item__description')]//b)")
            mz_code = None
            if mz_text:
                m = re.search(r"[A-Z]\d{2}\.\d{2}\.\d{3}", mz_text.strip(), flags=re.I)
                if m:
                    mz_code = m.group(0).upper()

            # Срок выполнения
            term = None
            term_spans = [t.strip() for t in it.xpath(".//div[contains(@class,'analyzes-item__add--list-item')]//span/text()") if t and t.strip()]
            for t in term_spans:
                if re.search(r"(день|дня|дней|час)", t, flags=re.I):
                    term = t
                    break
            if not term and term_spans:
                term = term_spans[0]

            # Цена
            price_text = it.xpath("string(.//div[contains(@class,'analyzes-item__total--sum')])")
            price = self._only_digits(price_text)

            current = tmp.get(key, {})
            tmp[key] = {
                "invitro": current.get("invitro") or invitro_code,
                "mz_code": current.get("mz_code") or mz_code,
                "term":    current.get("term")    or term,
                "price":   current.get("price")   or price
            }

        # сводим по названию: если несколько id — берём карточку с большим числом заполненных полей
        best: dict[str, dict] = {}
        for (title, _aid), data in tmp.items():
            score = sum(1 for v in data.values() if v)
            old = best.get(title)
            if not old or score > sum(1 for v in old.values() if v):
                best[title] = data

        self.total_analyses += len(best)
        return best

    # ---------- 6) Excel ----------
    @staticmethod
    def _sheet_name(name: str, used: set[str]) -> str:
        nm = re.sub(r'[:\\/?*\[\]]', "_", name)[:31] or "Sheet"
        base, i = nm, 1
        while nm in used:
            suf = f"_{i}"
            nm = base[:31 - len(suf)] + suf
            i += 1
        used.add(nm)
        return nm

    @staticmethod
    def _price_to_int(val):
        if val is None:
            return None
        s = re.sub(r"[^\d]", "", str(val))
        return int(s) if s.isdigit() else None

    def save_to_excel(self, data: dict, filename="analyses.xlsx"):
        """Каждый город — отдельный лист. Колонки по ТЗ."""
        if not data:
            print("Пустые данные — нечего сохранять.")
            return

        cols = [
            "Категория",
            "Подкатегория",
            "Название анализа",
            "Код анализа (ИНВИТРО)",
            "Код по номенклатуре МЗ РФ",
            "Срок выполнения",
            "Стоимость",
        ]

        used = set()
        with pd.ExcelWriter(filename, engine="openpyxl") as wr:
            for city, cats in data.items():
                rows = []
                for cat, subs in (cats or {}).items():
                    for sub, analyses in (subs or {}).items():
                        for title, info in (analyses or {}).items():
                            rows.append({
                                "Категория": cat,
                                "Подкатегория": sub,
                                "Название анализа": title,
                                "Код анализа (ИНВИТРО)": (info or {}).get("invitro"),
                                "Код по номенклатуре МЗ РФ": (info or {}).get("mz_code"),
                                "Срок выполнения": (info or {}).get("term"),
                                "Стоимость": self._price_to_int((info or {}).get("price")),
                            })
                df = pd.DataFrame(rows, columns=cols)
                sheet = self._sheet_name(city, used)
                df.to_excel(wr, sheet_name=sheet, index=False)

                # простая автоширина
                ws = wr.sheets[sheet]
                for idx, col in enumerate(cols, start=1):
                    max_len = max([len(str(col))] + [len(str(x)) for x in df[col].fillna("")])
                    ws.column_dimensions[ws.cell(row=1, column=idx).column_letter].width = min(max_len + 2, 60)

        print(f"Файл сохранён: {filename}")

    # ---------- 7) сбор по одному городу (параллельно по подкатегориям) ----------
    async def collect_city(self, city_name: str, city_code: str) -> tuple[str, dict]:
        started = time.perf_counter()

        cat_rows = await self.parse_categories(city_code)
        tasks = [
            self._collect_subcategory(row["category"], row["subcategory"], row["sub_url"])
            for row in cat_rows
        ]

        city_dict: dict[str, dict] = {}
        for cat_name, sub_name, analyses in await asyncio.gather(*tasks):
            if not analyses:
                continue
            city_dict.setdefault(cat_name, {})
            city_dict[cat_name][sub_name] = analyses

        self.timing_city[city_name] = round(time.perf_counter() - started, 3)
        return city_name, city_dict

    async def _collect_subcategory(self, cat_name: str, sub_name: str, sub_url: str):
        analyses = await self.parse_analyzes(sub_url)
        return cat_name, sub_name, analyses

    # ---------- 8) точка входа (async) ----------
    async def run_async(self):
        self.get_cities_from_file()

        timeout = aiohttp.ClientTimeout(total=None, connect=20, sock_connect=20, sock_read=30)
        connector = aiohttp.TCPConnector(limit=MAX_CONCURRENCY, ssl=False)

        start_total = time.perf_counter()

        async with aiohttp.ClientSession(headers=HEADERS, timeout=timeout, connector=connector) as sess:
            self.session = sess

            cities = await self.get_code_cities()
            if not cities:
                print("Города не найдены.")
                return {}

            # параллельная сборка по всем городам
            tasks = [self.collect_city(name, code) for name, code in cities]
            results = await asyncio.gather(*tasks)

        total_time = round(time.perf_counter() - start_total, 3)

        big: dict[str, dict] = {city_name: city_dict for city_name, city_dict in results}

        # отчёт
        print("\n=== Готово ===")
        print(f"Городов: {len(big)}")
        print(f"Анализов всего: {self.total_analyses}")
        print(f"Время общее: {total_time} сек")
        if self.timing_city:
            print("По городам:")
            for k, v in self.timing_city.items():
                print(f" - {k}: {v} сек")

        # Excel
        self.save_to_excel(big, filename="analyses.xlsx")
        return big

def main():
    app = CityCollector()
    asyncio.run(app.run_async())

if __name__ == "__main__":
    main()
