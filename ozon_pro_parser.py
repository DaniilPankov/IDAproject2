import asyncio
import re
import pandas as pd
from playwright.async_api import async_playwright

# --- НАСТРОЙКИ ---
MAX_ITEMS = 200
MIN_PRICE_THRESHOLD = 40000
STOP_WORDS = ["чехол", "пленка", "стекло", "накладка", "держатель", "кабель", "зарядное", "сумка", "рюкзак",
              "блок питания"]
CLEAN_NAME_REGEX = re.compile(r'(\d+[\s]*баллов.*)|(рассрочка.*)|(осталось.*)|(распродажа.*)|(товар уценен.*)',
                              re.IGNORECASE)


async def scroll_page_smart(page):
    print("   [⬇] Подгрузка... ", end="", flush=True)
    try:
        for _ in range(6):
            await page.mouse.wheel(0, 1500)
            await asyncio.sleep(0.8)
            print(".", end="", flush=True)
    except:
        pass
    print(" OK")


def clean_product_name(raw_name):
    clean = CLEAN_NAME_REGEX.sub('', raw_name)
    return clean.strip()


def extract_specs(name):
    """
    Вытаскивает характеристики из названия ноутбука.
    Возвращает словарь с CPU, RAM, SSD, GPU.
    """
    name_lower = name.lower()
    specs = {
        "cpu_brand": "Other",
        "cpu_series": "Unknown",
        "ram_gb": None,
        "ssd_gb": None,
        "gpu_type": "Integrated/Unknown"
    }

    # 1. ПОИСК RAM (ОЗУ)
    # Ищем паттерны: "16 ГБ", "16gb", "16 гб", "RAM 16"
    ram_match = re.search(r'(\d+)\s*(гб|gb|g|г|ram)', name_lower)
    if ram_match:
        try:
            ram = int(ram_match.group(1))
            # Фильтр: память не может быть 1 или 512 (это скорее SSD), обычно 8, 16, 32, 64
            if 4 <= ram <= 128:
                specs["ram_gb"] = ram
        except:
            pass

    # 2. ПОИСК SSD (Накопитель)
    # Ищем: "512 ГБ", "512 ssd", "1 тб", "1tb"
    ssd_match = re.search(r'(\d+)\s*(ssd|ссд)', name_lower)
    tb_match = re.search(r'(\d+)\s*(тб|tb)', name_lower)

    if tb_match:
        try:
            specs["ssd_gb"] = int(tb_match.group(1)) * 1024
        except:
            pass
    elif ssd_match:
        try:
            val = int(ssd_match.group(1))
            if val > 120:  # SSD обычно больше 120 Гб
                specs["ssd_gb"] = val
        except:
            pass
    # Если не нашли слово SSD, но есть большое число рядом с ГБ, и это не RAM
    elif not specs["ssd_gb"] and specs["ram_gb"]:
        # Ищем число отличное от RAM
        storage_candidates = re.findall(r'(\d+)\s*(гб|gb)', name_lower)
        for val, _ in storage_candidates:
            v_int = int(val)
            if v_int in [256, 512, 1000, 1024, 2048] and v_int != specs["ram_gb"]:
                specs["ssd_gb"] = v_int
                break

    # 3. ПРОЦЕССОР (CPU)
    if "intel" in name_lower:
        specs["cpu_brand"] = "Intel"
        if "i3" in name_lower:
            specs["cpu_series"] = "Core i3"
        elif "i5" in name_lower:
            specs["cpu_series"] = "Core i5"
        elif "i7" in name_lower:
            specs["cpu_series"] = "Core i7"
        elif "i9" in name_lower:
            specs["cpu_series"] = "Core i9"
        elif "celeron" in name_lower:
            specs["cpu_series"] = "Celeron"
        elif "pentium" in name_lower:
            specs["cpu_series"] = "Pentium"
    elif "amd" in name_lower or "ryzen" in name_lower:
        specs["cpu_brand"] = "AMD"
        if "ryzen 3" in name_lower:
            specs["cpu_series"] = "Ryzen 3"
        elif "ryzen 5" in name_lower:
            specs["cpu_series"] = "Ryzen 5"
        elif "ryzen 7" in name_lower:
            specs["cpu_series"] = "Ryzen 7"
        elif "ryzen 9" in name_lower:
            specs["cpu_series"] = "Ryzen 9"
    elif "apple" in name_lower or "macbook" in name_lower:
        specs["cpu_brand"] = "Apple"
        if "m1" in name_lower:
            specs["cpu_series"] = "M1"
        elif "m2" in name_lower:
            specs["cpu_series"] = "M2"
        elif "m3" in name_lower:
            specs["cpu_series"] = "M3"

    # 4. ВИДЕОКАРТА (GPU)
    if "rtx" in name_lower:
        specs["gpu_type"] = "NVIDIA RTX"
        # Попробуем найти модель (3050, 3060, 4060)
        gpu_model = re.search(r'rtx\s*(\d{4})', name_lower)
        if gpu_model:
            specs["gpu_type"] = f"RTX {gpu_model.group(1)}"
    elif "gtx" in name_lower:
        specs["gpu_type"] = "NVIDIA GTX"
    elif "radeon" in name_lower:
        specs["gpu_type"] = "AMD Radeon"

    return specs


async def find_perfect_card_container(link_locator):
    current_element = link_locator
    best_candidate = None
    try:
        for _ in range(5):
            current_element = current_element.locator("xpath=..")
            count = await current_element.locator("a[href*='/product/']").count()
            if count == 1:
                best_candidate = current_element
            elif count > 1:
                break
    except:
        return None
    return best_candidate


async def run_parsing():
    print(f"[INIT] ЗАПУСК v5.0 (С извлечением характеристик)...")
    print("Нажми Ctrl+C для сохранения результата.")

    all_products = []

    async with async_playwright() as p:
        try:
            browser = await p.chromium.connect_over_cdp("http://localhost:9222")
            context = browser.contexts[0]
            page = context.pages[0]

            base_url = re.sub(r"[?&]page=\d+", "", page.url)
            separator = "&" if "?" in base_url else "?"

            seen_ids = set()
            page_num = 1

            while len(all_products) < MAX_ITEMS:
                try:
                    target_url = f"{base_url}{separator}page={page_num}"
                    print(f"\n>>> Страница {page_num} (В базе: {len(all_products)})")

                    await page.goto(target_url, wait_until="domcontentloaded")
                    await scroll_page_smart(page)

                    links = await page.locator("a[href*='/product/']").all()
                    items_on_page = 0

                    for link in links:
                        if len(all_products) >= MAX_ITEMS: break
                        try:
                            href = await link.get_attribute("href")
                            if not href: continue

                            id_match = re.search(r'-(\d+)/', href)
                            prod_id = id_match.group(1) if id_match else href

                            if prod_id in seen_ids: continue

                            card = await find_perfect_card_container(link)
                            if not card: continue

                            card_text = await card.inner_text()
                            card_html = await card.inner_html()

                            raw_name = await link.inner_text()
                            if len(raw_name) < 5:
                                lines = card_text.split('\n')
                                for line in lines:
                                    if len(line) > 15 and "₽" not in line:
                                        raw_name = line
                                        break

                            name = clean_product_name(raw_name)
                            if len(name) < 10 or any(w in name.lower() for w in STOP_WORDS):
                                continue

                            # Цена
                            price_candidates = re.findall(r'(\d[\d\s]*?)₽', card_text)
                            valid_prices = []
                            for p_str in price_candidates:
                                clean_num = int(re.sub(r'\s+', '', p_str))
                                if clean_num > MIN_PRICE_THRESHOLD:
                                    valid_prices.append(clean_num)

                            if not valid_prices: continue
                            final_price = min(valid_prices)

                            # Рейтинг
                            rating = None
                            rating_match = re.search(r'>\s*([1-5][.,]\d)\s*<', card_html)
                            if not rating_match:
                                rating_match = re.search(r'Рейтинг[:\s]+([1-5][.,]\d)', card_html)
                            if rating_match:
                                rating = float(rating_match.group(1).replace(',', '.'))

                            # Отзывы
                            reviews = 0
                            reviews_match = re.search(r'(\d+)\s+отзыв', card_text)
                            if reviews_match:
                                reviews = int(reviews_match.group(1))

                            # === НОВОЕ: ИЗВЛЕЧЕНИЕ ХАРАКТЕРИСТИК ===
                            specs = extract_specs(name)

                            print(
                                f"   [+] {final_price}₽ | {specs['cpu_brand']} {specs['ram_gb']}GB/{specs['ssd_gb']}GB | {specs['gpu_type']}")

                            item_data = {
                                "name": name,
                                "price": final_price,
                                "rating": rating,
                                "reviews": reviews,
                                "cpu_brand": specs["cpu_brand"],
                                "cpu_model": specs["cpu_series"],
                                "ram_gb": specs["ram_gb"],
                                "ssd_gb": specs["ssd_gb"],
                                "gpu": specs["gpu_type"],
                                "link": "https://www.ozon.ru" + href.split("?")[0]
                            }

                            all_products.append(item_data)
                            seen_ids.add(prod_id)
                            items_on_page += 1

                        except Exception:
                            continue

                    print(f"   ---> Добавлено: {items_on_page}")

                    if items_on_page == 0 and len(links) == 0:
                        break
                    page_num += 1
                    await asyncio.sleep(2)

                except Exception as e:
                    print(f"[PAGE ERROR] {e}")
                    break

        except KeyboardInterrupt:
            print("\n[STOP] Остановка...")
        finally:
            print("=" * 40)
            if all_products:
                df = pd.DataFrame(all_products)
                df.to_csv("laptops_full_specs.csv", index=False, encoding="utf-8-sig")
                print("✅ Данные сохранены в 'laptops_full_specs.csv'")
                print(df.head())
            else:
                print("❌ Данных нет")


if __name__ == "__main__":
    import os

    if os.name == 'nt':
        asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())
    asyncio.run(run_parsing())