import asyncio
import re
import pandas as pd
import random
from playwright.async_api import async_playwright

# --- НАСТРОЙКИ ---
MAX_ITEMS = 500
MIN_PRICE_THRESHOLD = 40000  # Минимальный порог цены для парсинга
STOP_WORDS = ["чехол", "пленка", "стекло", "накладка", "держатель", "кабель", "зарядное", "сумка", "рюкзак",
              "блок питания"]
CLEAN_NAME_REGEX = re.compile(r'(\d+[\s]*баллов.*)|(рассрочка.*)|(осталось.*)|(распродажа.*)|(товар уценен.*)',
                              re.IGNORECASE)

OZON_SEARCH_URL = "https://www.ozon.ru/category/noutbuki-15692/?currency_price=60000.000%3B1186143.000&deny_category_prediction=true&from_global=true&text=%D0%9D%D0%BE%D1%83%D1%82%D0%B1%D1%83%D0%BA"

async def open_ozon_with_url(page):
    """Открывает браузер и переходит по готовому URL Ozon."""
    print(f"[AUTO] Перехожу по URL с параметрами поиска...")
    try:
        await page.goto(OZON_SEARCH_URL, wait_until='domcontentloaded', timeout=60000)
        print("[AUTO] Страница загружена.")

        await asyncio.sleep(random.uniform(2, 4))

        try:
            close_selectors = [
                'button:has-text("Принять")',
                'button:has-text("Закрыть")',
                'button[aria-label="Закрыть"]',
                'div[data-widget="modal"] button',
                '.close-button'
            ]
            for selector in close_selectors:
                try:
                    close_btn = page.locator(selector).first
                    if await close_btn.count() > 0 and await close_btn.is_visible():
                        await close_btn.click()
                        print("[AUTO] Закрыл всплывающее окно.")
                        await asyncio.sleep(1)
                        break
                except:
                    continue
        except Exception as e:
            print(f"[AUTO] Не удалось закрыть всплывающее окно (может и не быть): {e}")

        return page
    except Exception as e:
        print(f"[ERROR] Не удалось загрузить страницу: {e}")
        # Можно попробовать перезагрузить
        await page.reload(wait_until='domcontentloaded')
        return page


async def scroll_page_smart(page):
    print("   [⬇] Подгрузка товаров... ", end="", flush=True)
    try:
        for i in range(8):  # Увеличим количество прокруток
            # Прокручиваем на разную высоту для естественности
            scroll_height = random.randint(800, 1500)
            await page.mouse.wheel(0, scroll_height)
            # Случайная задержка между прокрутками
            await asyncio.sleep(random.uniform(0.8, 1.5))
            print(".", end="", flush=True)
    except Exception as e:
        print(f"Ошибка прокрутки: {e}")
    print(" OK")


def clean_product_name(raw_name):
    """Очищает название продукта от рекламных фраз."""
    clean = CLEAN_NAME_REGEX.sub('', raw_name)
    return clean.strip()


def extract_specs(name):
    """Извлекает характеристики из названия ноутбука."""
    name_lower = name.lower()
    specs = {
        "cpu_brand": "Other",
        "cpu_series": "Unknown",
        "ram_gb": None,
        "ssd_gb": None,
        "gpu_type": "Integrated/Unknown"
    }

    # 1. ПОИСК RAM (ОЗУ)
    ram_match = re.search(r'(\d+)\s*(гб|gb|g|г|ram)', name_lower)
    if ram_match:
        try:
            ram = int(ram_match.group(1))
            if 4 <= ram <= 128:
                specs["ram_gb"] = ram
        except:
            pass

    # 2. ПОИСК SSD (Накопитель)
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
            if val > 120:
                specs["ssd_gb"] = val
        except:
            pass
    elif not specs["ssd_gb"] and specs["ram_gb"]:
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
        gpu_model = re.search(r'rtx\s*(\d{4})', name_lower)
        if gpu_model:
            specs["gpu_type"] = f"RTX {gpu_model.group(1)}"
    elif "gtx" in name_lower:
        specs["gpu_type"] = "NVIDIA GTX"
    elif "radeon" in name_lower:
        specs["gpu_type"] = "AMD Radeon"

    return specs


async def find_perfect_card_container(link_locator):
    """Находит контейнер карточки товара."""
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
    print(f"[INIT] ЗАПУСК ПАРСЕРА OZON (с готовым URL)...")
    print("Нажмите Ctrl+C для сохранения результата и выхода.")

    all_products = []

    async with async_playwright() as p:
        try:
            # Запускаем браузер в НЕ headless-режиме (видимый)
            print("[INFO] Запускаю браузер...")
            browser = await p.chromium.launch(
                headless=False,  # Окно браузера будет видно
                slow_mo=100,  # Замедление действий (мс) для наглядности и обхода защиты
                args=[
                    '--disable-blink-features=AutomationControlled',  # Скрываем автоматизацию
                    '--start-maximized'  # Запуск в maximized окне
                ]
            )

            # Создаем контекст с настройками, имитирующими обычного пользователя
            context = await browser.new_context(
                viewport={'width': 1920, 'height': 1080},
                user_agent='Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
                java_script_enabled=True
            )
            page = await context.new_page()

            # Шаг 1: Открываем Ozon по готовому URL
            await open_ozon_with_url(page)

            # Проверяем, что мы на нужной странице (можно проверить по заголовку или URL)
            print(f"[INFO] Текущий URL: {page.url}")

            # Извлекаем базовый URL без номера страницы для навигации
            base_url = re.sub(r"[?&]page=\d+", "", page.url)
            separator = "&" if "?" in base_url else "?"

            seen_ids = set()
            page_num = 1
            consecutive_empty_pages = 0  # Счетчик пустых страниц подряд

            # Основной цикл парсинга по страницам
            while len(all_products) < MAX_ITEMS and consecutive_empty_pages < 3:
                try:
                    # Формируем URL для конкретной страницы
                    if page_num == 1:
                        target_url = page.url  # Для первой страницы используем текущий URL
                    else:
                        target_url = f"{base_url}{separator}page={page_num}"

                    print(f"\n>>> Страница {page_num} (найдено: {len(all_products)}/{MAX_ITEMS})")

                    if page_num > 1:
                        await page.goto(target_url, wait_until="domcontentloaded", timeout=30000)

                    # Прокручиваем для подгрузки всех товаров
                    await scroll_page_smart(page)

                    # Даем странице время на реакцию после прокрутки
                    await asyncio.sleep(random.uniform(1, 2))

                    # Ищем все ссылки на товары
                    links = await page.locator("a[href*='/product/']").all()
                    print(f"   [INFO] На странице найдено {len(links)} товарных ссылок.")

                    items_on_page = 0

                    # Обрабатываем каждую найденную ссылку
                    for link in links:
                        if len(all_products) >= MAX_ITEMS:
                            break
                        try:
                            href = await link.get_attribute("href")
                            if not href:
                                continue

                            # Извлекаем ID товара из ссылки
                            id_match = re.search(r'-(\d+)/', href)
                            prod_id = id_match.group(1) if id_match else href

                            if prod_id in seen_ids:
                                continue  # Пропускаем уже обработанные товары

                            # Находим контейнер карточки
                            card = await find_perfect_card_container(link)
                            if not card:
                                continue

                            card_text = await card.inner_text()
                            card_html = await card.inner_html()

                            # Извлекаем название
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

                            # Извлекаем цену
                            price_candidates = re.findall(r'(\d[\d\s]*?)₽', card_text)
                            valid_prices = []
                            for p_str in price_candidates:
                                clean_num = int(re.sub(r'\s+', '', p_str))
                                if clean_num > MIN_PRICE_THRESHOLD:
                                    valid_prices.append(clean_num)

                            if not valid_prices:
                                continue
                            final_price = min(valid_prices)  # Берем минимальную цену (со скидкой)

                            # Извлекаем рейтинг
                            rating = None
                            rating_match = re.search(r'>\s*([1-5][.,]\d)\s*<', card_html)
                            if not rating_match:
                                rating_match = re.search(r'Рейтинг[:\s]+([1-5][.,]\d)', card_html)
                            if rating_match:
                                try:
                                    rating = float(rating_match.group(1).replace(',', '.'))
                                except:
                                    pass

                            # Извлекаем количество отзывов
                            reviews = 0
                            reviews_match = re.search(r'(\d+)\s+отзыв', card_text)
                            if reviews_match:
                                try:
                                    reviews = int(reviews_match.group(1))
                                except:
                                    pass

                            # Извлекаем характеристики
                            specs = extract_specs(name)

                            # Выводим информацию о найденном товаре
                            print(
                                f"   [+] {final_price}₽ | {specs['cpu_brand']} {specs['ram_gb']}GB/{specs['ssd_gb']}GB | {specs['gpu_type']} | {name[:50]}...")

                            # Формируем данные для сохранения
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
                                "link": "https://www.ozon.ru" + href.split("?")[0] if href.startswith("/") else href
                            }

                            all_products.append(item_data)
                            seen_ids.add(prod_id)
                            items_on_page += 1

                        except Exception as e:
                            # Пропускаем ошибки в отдельных товарах и продолжаем
                            continue

                    print(f"   ---> На странице обработано: {items_on_page} товаров")

                    # Логика остановки: если несколько страниц подряд пустые
                    if items_on_page == 0:
                        consecutive_empty_pages += 1
                        print(f"   [INFO] Пустая страница. Счетчик: {consecutive_empty_pages}/3")
                    else:
                        consecutive_empty_pages = 0  # Сброс счетчика, если нашли товары

                    # Переход к следующей странице
                    page_num += 1

                    # Случайная пауза между страницами (чтобы не быть похожим на бота)
                    if len(all_products) < MAX_ITEMS:
                        delay = random.uniform(2, 5)
                        print(f"   [INFO] Пауза {delay:.1f} сек. перед следующей страницей...")
                        await asyncio.sleep(delay)

                except Exception as e:
                    print(f"[ERROR] Ошибка при обработке страницы {page_num}: {e}")
                    break

        except KeyboardInterrupt:
            print("\n[INFO] Парсинг прерван пользователем (Ctrl+C).")
        except Exception as e:
            print(f"[ERROR] Критическая ошибка: {e}")
        finally:
            # Закрываем браузер
            try:
                await browser.close()
            except:
                pass

            # Сохраняем результаты
            print("=" * 50)
            if all_products:
                df = pd.DataFrame(all_products)
                filename = f"ozon_laptops_{pd.Timestamp.now().strftime('%Y%m%d_%H%M%S')}.csv"
                df.to_csv(filename, index=False, encoding="utf-8-sig")
                print(f"✅ Данные сохранены в файл: '{filename}'")
                print(f"📊 Всего собрано товаров: {len(df)}")
                print(f"💰 Диапазон цен: {df['price'].min()}₽ - {df['price'].max()}₽")
                if df['rating'].notna().any():
                    print(f"⭐ Средний рейтинг: {df['rating'].mean():.2f}")
                print("\nПервые 5 записей:")
                print(df.head())
            else:
                print("❌ Не удалось собрать данные.")


if __name__ == "__main__":
    # Настройка для Windows
    import os

    if os.name == 'nt':
        asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())

    print("=" * 60)
    print("ПАРСЕР OZON: НОУТБУКИ ОТ 60 000₽")
    print("=" * 60)
    print("[ПРИМЕЧАНИЕ] Браузер откроется в новом окне.")
    print("            Не закрывайте его до завершения работы.")
    print("            Если появится CAPTCHA, решите её вручную.")
    print("=" * 60)

    # Запуск основного процесса парсинга
    asyncio.run(run_parsing())