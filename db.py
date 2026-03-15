import aiosqlite

class Database:
    def __init__(self, db_name):
        self.db_name = db_name
        self.conn = None
        self._categories_cache = None

    async def connect(self):
        self.conn = await aiosqlite.connect(self.db_name, timeout=10)
        await self.conn.execute("PRAGMA foreign_keys = ON")
        await self.conn.execute("PRAGMA journal_mode = WAL")
        await self.conn.execute("PRAGMA synchronous = NORMAL")

        await self.create_tables()

        # МИГРАЦИЯ: Добавляем parent_id, если его нет
        try:
            await self.conn.execute("ALTER TABLE categories ADD COLUMN parent_id INTEGER DEFAULT NULL")
            await self.conn.commit()
        except:
            pass

        print(f"📊 База данных '{self.db_name}' подключена (WAL mode ON + Hierarchy)")

    async def close(self):
        if self.conn:
            await self.conn.close()
            print("📊 База данных отключена")

    async def create_tables(self):
        await self.conn.execute('''
            CREATE TABLE IF NOT EXISTS categories (
                category_id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                parent_id INTEGER DEFAULT NULL,
                FOREIGN KEY (parent_id) REFERENCES categories (category_id) ON DELETE CASCADE
            )
        ''')

        await self.conn.execute('''
                CREATE TABLE IF NOT EXISTS items (
                    item_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT,
                    description TEXT,
                    price REAL,
                    photo TEXT,
                    category_id INTEGER,
                    availability TEXT DEFAULT 'В наличии',
                    FOREIGN KEY (category_id) REFERENCES categories (category_id) ON DELETE CASCADE
                )
            ''')

        await self.conn.execute('CREATE TABLE IF NOT EXISTS users (user_id INTEGER PRIMARY KEY, username TEXT)')
        await self.conn.execute('CREATE TABLE IF NOT EXISTS cart (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, item_id INTEGER)')
        await self.conn.execute('''
            CREATE TABLE IF NOT EXISTS orders (
                order_id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                full_name TEXT,
                phone TEXT,
                total_price REAL,
                status TEXT DEFAULT 'Принят',
                order_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(user_id) REFERENCES users(user_id)
            )
        ''')
        await self.conn.execute('''
            CREATE TABLE IF NOT EXISTS order_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                order_id INTEGER,
                item_name TEXT,
                price REAL,
                FOREIGN KEY(order_id) REFERENCES orders(order_id) ON DELETE CASCADE
            )
        ''')

        await self.conn.execute('CREATE INDEX IF NOT EXISTS idx_items_category ON items(category_id)')
        await self.conn.execute('CREATE INDEX IF NOT EXISTS idx_cart_user ON cart(user_id)')
        await self.conn.execute('CREATE INDEX IF NOT EXISTS idx_cat_parent ON categories(parent_id)')
        await self.conn.commit()

    # --- РАБОТА С КАТЕГОРИЯМИ ---

    async def get_main_categories(self):
        async with self.conn.execute("SELECT category_id, name FROM categories WHERE parent_id IS NULL") as cursor:
            return await cursor.fetchall()

    async def get_subcategories(self, parent_id):
        async with self.conn.execute("SELECT category_id, name FROM categories WHERE parent_id = ?", (parent_id,)) as cursor:
            return await cursor.fetchall()

    async def has_subcategories(self, category_id):
        async with self.conn.execute("SELECT 1 FROM categories WHERE parent_id = ? LIMIT 1", (category_id,)) as cursor:
            res = await cursor.fetchone()
            return res is not None

    async def add_category(self, name, parent_id=None):
        await self.conn.execute("INSERT INTO categories (name, parent_id) VALUES (?, ?)", (name, parent_id))
        await self.conn.commit()
        self._categories_cache = None

    async def get_categories(self):
        if self._categories_cache is not None:
            return self._categories_cache
        async with self.conn.execute("SELECT category_id, name FROM categories") as cursor:
            self._categories_cache = await cursor.fetchall()
            return self._categories_cache

    async def update_category_name(self, category_id, new_name):
        await self.conn.execute('UPDATE categories SET name = ? WHERE category_id = ?', (new_name, category_id))
        await self.conn.commit()
        self._categories_cache = None

    async def delete_category(self, category_id):
        await self.conn.execute('DELETE FROM cart WHERE item_id IN (SELECT item_id FROM items WHERE category_id = ?)', (category_id,))
        await self.conn.execute('DELETE FROM items WHERE category_id = ?', (category_id,))
        await self.conn.execute('DELETE FROM categories WHERE category_id = ?', (category_id,))
        await self.conn.commit()
        self._categories_cache = None

    # Метод для импорта: возвращает ID категории (находит существующую или создает новую)
    async def get_or_create_category(self, name, parent_id=None):
        # Ищем категорию с таким именем и таким родителем
        query = "SELECT category_id FROM categories WHERE name = ? AND "
        query += "parent_id IS ?" if parent_id is None else "parent_id = ?"

        async with self.conn.execute(query, (name, parent_id)) as cursor:
            res = await cursor.fetchone()
            if res:
                return res[0]

        # Если не нашли — создаем
        cursor = await self.conn.execute(
            "INSERT INTO categories (name, parent_id) VALUES (?, ?)",
            (name, parent_id)
        )
        await self.conn.commit()
        self._categories_cache = None
        return cursor.lastrowid

    # --- РАБОТА С ТОВАРАМИ ---

    async def add_item(self, name, description, price, photo, category_id, availability):
        await self.conn.execute(
            'INSERT INTO items (name, description, price, photo, category_id, availability) VALUES (?, ?, ?, ?, ?, ?)',
            (name, description, price, photo, category_id, availability)
        )
        await self.conn.commit()

    async def get_items_by_category(self, category_id):
        async with self.conn.execute(
                'SELECT item_id, name, description, price, photo, availability FROM items WHERE category_id = ?',
                (category_id,)
        ) as cursor:
            return await cursor.fetchall()

    async def get_item_by_id(self, item_id):
        async with self.conn.execute(
                'SELECT name, description, price, photo, category_id, availability FROM items WHERE item_id = ?',
                (item_id,)) as cursor:
            return await cursor.fetchone()

    async def update_item(self, item_id, column, value):
        allowed_columns = {'name', 'description', 'price', 'photo', 'availability'}
        if column not in allowed_columns: raise ValueError("Invalid column name")
        await self.conn.execute(f'UPDATE items SET {column} = ? WHERE item_id = ?', (value, item_id))
        await self.conn.commit()

    async def delete_item(self, item_id):
        await self.conn.execute('DELETE FROM cart WHERE item_id = ?', (item_id,))
        await self.conn.execute('DELETE FROM items WHERE item_id = ?', (item_id,))
        await self.conn.commit()

    async def search_items(self, query: str):
        # Используем оператор LIKE для частичного совпадения.
        # Знаки процента (%) означают "любые символы до и после запроса"
        sql = '''
            SELECT item_id, name, description, price, photo, availability 
            FROM items 
            WHERE name LIKE ? OR description LIKE ?
            LIMIT 20
        '''
        search_pattern = f"%{query}%"
        async with self.conn.execute(sql, (search_pattern, search_pattern)) as cursor:
            return await cursor.fetchall()

    # --- ЗАКАЗЫ, КОРЗИНА И ПОЛЬЗОВАТЕЛИ (сокращено для ясности) ---

    async def add_user(self, user_id, username):
        await self.conn.execute('INSERT OR IGNORE INTO users (user_id, username) VALUES (?, ?)', (user_id, username))
        await self.conn.commit()

    async def get_all_users(self):
        async with self.conn.execute('SELECT user_id FROM users') as cursor:
            rows = await cursor.fetchall()
            return [row[0] for row in rows]

    async def add_to_cart(self, user_id, item_id):
        await self.conn.execute('INSERT INTO cart (user_id, item_id) VALUES (?, ?)', (user_id, item_id))
        await self.conn.commit()

    async def remove_from_cart(self, user_id, item_id):
        # Удаляем только ОДНУ единицу товара (используем rowid для точности)
        query = '''
            DELETE FROM cart 
            WHERE rowid = (
                SELECT rowid FROM cart 
                WHERE user_id = ? AND item_id = ? 
                LIMIT 1
            )
        '''
        await self.conn.execute(query, (user_id, item_id))
        await self.conn.commit()

    async def get_cart_summary(self, user_id):
        query = '''
            SELECT items.name, items.price, items.item_id, COUNT(cart.item_id) as quantity
            FROM cart 
            JOIN items ON cart.item_id = items.item_id 
            WHERE cart.user_id = ?
            GROUP BY cart.item_id
        '''
        async with self.conn.execute(query, (user_id,)) as cursor:
            return await cursor.fetchall()

    async def clear_cart(self, user_id):
        await self.conn.execute('DELETE FROM cart WHERE user_id = ?', (user_id,))
        await self.conn.commit()

    async def save_order(self, user_id, full_name, phone, total_price, items):
        cursor = await self.conn.execute(
            'INSERT INTO orders (user_id, full_name, phone, total_price) VALUES (?, ?, ?, ?)',
            (user_id, full_name, phone, total_price)
        )
        order_id = cursor.lastrowid
        for name, price, _ in items:
            await self.conn.execute('INSERT INTO order_items (order_id, item_name, price) VALUES (?, ?, ?)', (order_id, name, price))
        await self.conn.commit()
        return order_id

    async def get_active_orders(self):
        async with self.conn.execute("SELECT order_id, user_id, total_price, status, order_date FROM orders WHERE status IN ('Принят', 'В пути 🚚') ORDER BY order_id DESC") as cursor:
            return await cursor.fetchall()

    async def get_history_orders(self):
        async with self.conn.execute("SELECT order_id, user_id, total_price, status, order_date FROM orders WHERE status IN ('Выполнен ✅', 'Отменен ❌') ORDER BY order_id DESC LIMIT 50") as cursor:
            return await cursor.fetchall()

    async def get_order_details(self, order_id):
        async with self.conn.execute('SELECT user_id, full_name, phone, total_price, status FROM orders WHERE order_id = ?', (order_id,)) as cursor:
            order = await cursor.fetchone()
        async with self.conn.execute('SELECT item_name, price FROM order_items WHERE order_id = ?', (order_id,)) as cursor:
            items = await cursor.fetchall()
        return order, items

    async def get_cart(self, user_id):
        query = '''
            SELECT items.name, items.price, items.item_id 
            FROM cart 
            JOIN items ON cart.item_id = items.item_id 
            WHERE cart.user_id = ?
        '''
        async with self.conn.execute(query, (user_id,)) as cursor:
            return await cursor.fetchall()

    # Метод для получения истории заказов конкретного пользователя
    async def get_user_orders(self, user_id):
        async with self.conn.execute(
                'SELECT order_id, total_price, status, order_date FROM orders WHERE user_id = ? ORDER BY order_id DESC LIMIT 5',
                (user_id,)
        ) as cursor:
            return await cursor.fetchall()

    async def update_order_status(self, order_id, new_status):
        async with self.conn.execute('SELECT user_id FROM orders WHERE order_id = ?', (order_id,)) as cursor:
            user = await cursor.fetchone()
        await self.conn.execute('UPDATE orders SET status = ? WHERE order_id = ?', (new_status, order_id))
        await self.conn.commit()
        return user[0] if user else None