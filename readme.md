# 🧪 Invitro Parser

![Python](https://img.shields.io/badge/Python-3.10%2B-blue)
![aiohttp](https://img.shields.io/badge/aiohttp-async-green)
![pandas](https://img.shields.io/badge/pandas-Excel%20Export-orange)
![License](https://img.shields.io/badge/license-MIT-green)

**Invitro Parser** — асинхронный парсер мед. анализов с сайта [invitro.ru](https://www.invitro.ru/).  
Собирает все категории и подкатегории анализов по городам и выгружает результат в Excel.

---

## ✨ Возможности
- 📡 Асинхронные запросы к сайту Invitro (aiohttp + asyncio)  
- 🏙️ Поддержка нескольких городов (из файла `cities.txt`)  
- 📑 Сбор категорий, подкатегорий и всех анализов с характеристиками:  
  - название  
  - код анализа (ИНВИТРО)  
  - код по номенклатуре МЗ РФ  
  - срок выполнения  
  - стоимость  
- 📊 Экспорт в Excel:  
  - отдельный лист для каждого города  
  - автоширина колонок  

---

## 📂 Структура проекта
```
.
├── main.py # основной код парсера
├── cities.txt # список городов (по одному в строке)
├── analyses.xlsx # результат (создаётся после запуска)
└── requirements.txt (опционально)
```
