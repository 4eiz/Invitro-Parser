# 🧪 Invitro Parser

![Python](https://img.shields.io/badge/Python-3.10%2B-blue)  
![aiohttp](https://img.shields.io/badge/aiohttp-async-green)  
![pandas](https://img.shields.io/badge/pandas-Excel%20Export-orange)  
![License](https://img.shields.io/badge/license-MIT-green)  

**Invitro Parser** — an asynchronous tool for collecting and structuring information about medical tests from [invitro.ru](https://www.invitro.ru/).  
The program automatically scrapes categories and subcategories of tests by city and generates a final Excel report.  

> 💡 This project is a test and demo version developed for a client from Kazakhstan.  

---

## ✨ Features
- 📡 Asynchronous requests to the Invitro website (aiohttp + asyncio)  
- 🏙️ Multi-city support (list from `cities.txt`)  
- 📑 Scraping categories, subcategories, and tests with key attributes:  
  - test name  
  - Invitro test code  
  - Ministry of Health RF nomenclature code  
  - processing time  
  - price  
- 📊 Automatic Excel export:  
  - separate sheet for each city  
  - auto-adjusted column widths for better readability  

---

## 📂 Project Structure
```
.
├── main.py # main parser code
├── cities.txt # list of cities (one per line)
├── analyses.xlsx # output file with results (created after run)
└── requirements.txt # project dependencies
```
