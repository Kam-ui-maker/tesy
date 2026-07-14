# -*- coding: utf-8 -*-
import sqlite3
import time
import threading
from datetime import datetime, timedelta
from flask import Flask, render_template, request, jsonify, session
import hashlib

app = Flask(__name__)
app.secret_key = 'charger_secret_key_2026'

# ==================== 配置参数 ====================
CHARGE_PRICE_PER_MIN = 0.05
PARKING_PRICE_PER_MIN = 0.10
PARKING_FREE_MINUTES = 15
MAX_VIOLATIONS = 3

# ==================== 数据库初始化 ====================
def init_db():
    conn = sqlite3.connect('charger.db')
    cursor = conn.cursor()
    
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL,
            role TEXT DEFAULT 'user',
            reservation_allowed INTEGER DEFAULT 1,
            violation_count INTEGER DEFAULT 0
        )
    ''')
    
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS stations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            address TEXT,
            latitude REAL DEFAULT 0,
            longitude REAL DEFAULT 0
        )
    ''')
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS sockets (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            station_id INTEGER NOT NULL,
            socket_num TEXT NOT NULL,
            status TEXT DEFAULT '空闲',
            user_id TEXT,
            start_time TEXT,
            end_time TEXT,
            charge_end_time TEXT,
            actual_end_time TEXT,
            order_id INTEGER,
            reservation_user TEXT,
            reservation_time TEXT,
            reservation_end_time TEXT,
            FOREIGN KEY (station_id) REFERENCES stations (id)
        )
    ''')
    
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            socket_id INTEGER NOT NULL,
            user_id TEXT NOT NULL,
            start_time TEXT NOT NULL,
            end_time TEXT NOT NULL,
            actual_end_time TEXT,
            duration_minutes INTEGER,
            actual_duration_minutes INTEGER DEFAULT 0,
            charge_fee REAL DEFAULT 0,
            parking_fee REAL DEFAULT 0,
            total_fee REAL DEFAULT 0,
            status TEXT DEFAULT '充电中',
            payment_status TEXT DEFAULT '未支付'
        )
    ''')
    
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS reservations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            socket_id INTEGER NOT NULL,
            user_id TEXT NOT NULL,
            reservation_time TEXT NOT NULL,
            end_time TEXT NOT NULL,
            status TEXT DEFAULT '待使用',
            violation INTEGER DEFAULT 0
        )
    ''')
    
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS settings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            key TEXT UNIQUE NOT NULL,
            value TEXT
        )
    ''')
    
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT NOT NULL,
            title TEXT NOT NULL,
            content TEXT NOT NULL,
            type TEXT DEFAULT 'info',
            is_read INTEGER DEFAULT 0,
            created_at TEXT NOT NULL
        )
    ''')
    
    # 插入默认用户
    users = [
        ('admin', hashlib.md5('admin123'.encode()).hexdigest(), 'admin', 1, 0),
        ('user', hashlib.md5('user123'.encode()).hexdigest(), 'user', 1, 0),
        ('zhangsan', hashlib.md5('123456'.encode()).hexdigest(), 'user', 1, 0),
        ('lisi', hashlib.md5('123456'.encode()).hexdigest(), 'user', 1, 0)
    ]
    for u in users:
        cursor.execute('SELECT COUNT(*) FROM users WHERE username = ?', (u[0],))
        if cursor.fetchone()[0] == 0:
            cursor.execute('INSERT INTO users (username, password, role, reservation_allowed, violation_count) VALUES (?, ?, ?, ?, ?)',
                           (u[0], u[1], u[2], u[3], u[4]))
    
    # 插入设置
    cursor.execute('SELECT COUNT(*) FROM settings WHERE key = ?', ('charge_price',))
    if cursor.fetchone()[0] == 0:
        cursor.execute('INSERT INTO settings (key, value) VALUES (?, ?)', ('charge_price', '0.05'))
        cursor.execute('INSERT INTO settings (key, value) VALUES (?, ?)', ('parking_price', '0.10'))
        cursor.execute('INSERT INTO settings (key, value) VALUES (?, ?)', ('parking_free', '15'))
        cursor.execute('INSERT INTO settings (key, value) VALUES (?, ?)', ('max_reserve_minutes', '120'))
    
    # 插入测试站点
    cursor.execute('SELECT COUNT(*) FROM stations')
    if cursor.fetchone()[0] == 0:
        cursor.execute('INSERT INTO stations (name, address, latitude, longitude) VALUES (?, ?, ?, ?)',
                       ('阳光花园充电站', '成都市武侯区阳光花园东门', 30.572, 104.061))
        cursor.execute('INSERT INTO stations (name, address, latitude, longitude) VALUES (?, ?, ?, ?)',
                       ('天府软件园充电站', '成都市高新区天府软件园B区', 30.548, 104.067))
        
        cursor.execute('INSERT INTO sockets (station_id, socket_num, status) VALUES (?, ?, ?)',
                       (1, 'A01', '空闲'))
        cursor.execute('INSERT INTO sockets (station_id, socket_num, status) VALUES (?, ?, ?)',
                       (1, 'A02', '空闲'))
        cursor.execute('INSERT INTO sockets (station_id, socket_num, status) VALUES (?, ?, ?)',
                       (1, 'A03', '空闲'))
        cursor.execute('INSERT INTO sockets (station_id, socket_num, status) VALUES (?, ?, ?)',
                       (2, 'B01', '空闲'))
        cursor.execute('INSERT INTO sockets (station_id, socket_num, status) VALUES (?, ?, ?)',
                       (2, 'B02', '空闲'))
    
    conn.commit()
    conn.close()
    print('✅ 数据库初始化完成！')

# ==================== 获取系统设置 ====================
def get_settings():
    conn = sqlite3.connect('charger.db')
    cursor = conn.cursor()
    cursor.execute('SELECT key, value FROM settings')
    settings = cursor.fetchall()
    conn.close()
    result = {}
    for key, value in settings:
        try:
            result[key] = float(value) if '.' in value or value.isdigit() else value
        except:
            result[key] = value
    return result

def update_setting(key, value):
    conn = sqlite3.connect('charger.db')
    cursor = conn.cursor()
    cursor.execute('UPDATE settings SET value = ? WHERE key = ?', (str(value), key))
    conn.commit()
    conn.close()

# ==================== 消息发送函数 ====================
def add_message(user_id, title, content, msg_type='info'):
    try:
        conn = sqlite3.connect('charger.db')
        cursor = conn.cursor()
        cursor.execute('''
            INSERT INTO messages (user_id, title, content, type, created_at)
            VALUES (?, ?, ?, ?, ?)
        ''', (user_id, title, content, msg_type, datetime.now().strftime('%Y-%m-%d %H:%M:%S')))
        conn.commit()
        conn.close()
        print(f'📩 消息已发送给 {user_id}: {title}')
    except Exception as e:
        print(f'❌ 添加消息错误: {e}')

# ==================== 预约超时检查 ====================
def check_reservation_timeout():
    try:
        conn = sqlite3.connect('charger.db')
        cursor = conn.cursor()
        now = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        
        cursor.execute('''
            SELECT r.id, r.socket_id, r.user_id, s.socket_num
            FROM reservations r
            JOIN sockets s ON r.socket_id = s.id
            WHERE r.status = '待使用' AND r.end_time < ?
        ''', (now,))
        expired = cursor.fetchall()
        
        for r in expired:
            rid, socket_id, user_id, socket_num = r
            
            cursor.execute('''
                UPDATE sockets 
                SET status = '空闲', reservation_user = NULL, 
                    reservation_time = NULL, reservation_end_time = NULL
                WHERE id = ?
            ''', (socket_id,))
            
            cursor.execute('''
                UPDATE reservations 
                SET status = '违约', violation = 1
                WHERE id = ?
            ''', (rid,))
            
            cursor.execute('''
                UPDATE users 
                SET violation_count = violation_count + 1
                WHERE username = ?
            ''', (user_id,))
            
            cursor.execute('''
                SELECT violation_count FROM users WHERE username = ?
            ''', (user_id,))
            count = cursor.fetchone()[0]
            if count >= MAX_VIOLATIONS:
                cursor.execute('''
                    UPDATE users SET reservation_allowed = 0 WHERE username = ?
                ''', (user_id,))
                print(f'🚫 用户 {user_id} 违约已达 {MAX_VIOLATIONS} 次，预约权限已暂停')
            
            add_message(
                user_id, 
                '预约超时', 
                f'插座 {socket_num} 预约已超时，已自动释放（违约 {count} 次）', 
                'reservation_timeout'
            )
            
            print(f'⏰ 预约 {rid} 超时，用户 {user_id} 违约记录+1')
        
        conn.commit()
        conn.close()
    except Exception as e:
        print(f'❌ 检查预约超时出错: {e}')
        import traceback
        traceback.print_exc()

def start_reservation_checker():
    def checker():
        while True:
            time.sleep(30)
            check_reservation_timeout()
    thread = threading.Thread(target=checker, daemon=True)
    thread.start()
    print('✅ 预约超时检查线程已启动')

# ==================== 充电任务管理 ====================
charging_threads = {}
stop_charging_flags = {}

def charge_worker(socket_id, duration_minutes, user_id, order_id):
    try:
        end_time = datetime.now() + timedelta(minutes=duration_minutes)
        end_time_str = end_time.strftime('%Y-%m-%d %H:%M:%S')
        start_time_str = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        stop_charging_flags[socket_id] = False
        
        add_message(
            user_id,
            '充电开始',
            f'插座 {socket_id} 已开始充电，预计 {duration_minutes} 分钟后完成',
            'charge_start'
        )
        print(f'🔋 插座 {socket_id} 开始充电')
        
        elapsed = 0
        while elapsed < duration_minutes * 60:
            if stop_charging_flags.get(socket_id, False):
                actual_end_time = datetime.now()
                actual_end_str = actual_end_time.strftime('%Y-%m-%d %H:%M:%S')
                actual_duration = round(elapsed / 60, 1)
                
                conn = sqlite3.connect('charger.db')
                cursor = conn.cursor()
                settings = get_settings()
                charge_price = settings.get('charge_price', 0.05)
                current_fee = round(actual_duration * charge_price, 2)
                
                cursor.execute('''
                    UPDATE sockets 
                    SET status = '空闲', user_id = NULL, start_time = NULL, 
                        end_time = NULL, charge_end_time = NULL, 
                        actual_end_time = ?, order_id = NULL
                    WHERE id = ?
                ''', (actual_end_str, socket_id))
                cursor.execute('''
                    UPDATE orders 
                    SET status = '待支付',
                        actual_end_time = ?,
                        actual_duration_minutes = ?,
                        charge_fee = ?,
                        total_fee = ?,
                        payment_status = '未支付'
                    WHERE id = ?
                ''', (actual_end_str, actual_duration, current_fee, current_fee, order_id))
                conn.commit()
                conn.close()
                
                add_message(
                    user_id,
                    '充电已中断',
                    f'插座 {socket_id} 充电已停止，实际充电 {actual_duration} 分钟，费用 {current_fee} 元，请完成支付',
                    'charge_stopped'
                )
                
                if socket_id in stop_charging_flags:
                    del stop_charging_flags[socket_id]
                if socket_id in charging_threads:
                    del charging_threads[socket_id]
                return
            
            time.sleep(1)
            elapsed += 1
            
            if elapsed % 5 == 0:
                settings = get_settings()
                charge_price = settings.get('charge_price', 0.05)
                current_charge_fee = round((elapsed / 60) * charge_price, 2)
                
                conn = sqlite3.connect('charger.db')
                cursor = conn.cursor()
                cursor.execute('''
                    UPDATE orders 
                    SET charge_fee = ?,
                        total_fee = ?
                    WHERE id = ?
                ''', (current_charge_fee, current_charge_fee, order_id))
                conn.commit()
                conn.close()
        
        # 充电完成
        charge_end_time = datetime.now()
        charge_end_str = charge_end_time.strftime('%Y-%m-%d %H:%M:%S')
        
        settings = get_settings()
        charge_price = settings.get('charge_price', 0.05)
        charge_fee = round(duration_minutes * charge_price, 2)
        
        conn = sqlite3.connect('charger.db')
        cursor = conn.cursor()
        cursor.execute('''
            UPDATE sockets 
            SET status = '待移车', 
                charge_end_time = ?,
                end_time = ?,
                actual_end_time = ?
            WHERE id = ?
        ''', (charge_end_str, end_time_str, charge_end_str, socket_id))
        cursor.execute('''
            UPDATE orders 
            SET status = '待移车', 
                charge_fee = ?,
                total_fee = ?,
                end_time = ?,
                actual_end_time = ?,
                actual_duration_minutes = ?
            WHERE id = ?
        ''', (charge_fee, charge_fee, end_time_str, charge_end_str, duration_minutes, order_id))
        conn.commit()
        conn.close()
        
        add_message(
            user_id,
            '充电完成',
            f'插座 {socket_id} 充电已完成，费用 {charge_fee} 元，请及时移车',
            'charge_done'
        )
        
        print(f'✅ 插座 {socket_id} 充电完成！充电费 {charge_fee} 元')
        
        if socket_id in charging_threads:
            del charging_threads[socket_id]
        if socket_id in stop_charging_flags:
            del stop_charging_flags[socket_id]
        
        threading.Thread(target=parking_monitor, args=(socket_id, order_id, charge_fee), daemon=True).start()
        
    except Exception as e:
        print(f'❌ 充电出错: {e}')
        import traceback
        traceback.print_exc()

def parking_monitor(socket_id, order_id, charge_fee):
    try:
        conn = sqlite3.connect('charger.db')
        cursor = conn.cursor()
        cursor.execute('SELECT charge_end_time, user_id FROM sockets WHERE id = ?', (socket_id,))
        row = cursor.fetchone()
        conn.close()
        
        if not row or not row[0]:
            return
        
        charge_end_dt = datetime.strptime(row[0], '%Y-%m-%d %H:%M:%S')
        user_id = row[1] if row[1] else ''
        
        settings = get_settings()
        parking_free = int(settings.get('parking_free', 15))
        add_message(
            user_id,
            '待移车提醒',
            f'插座 {socket_id} 充电已完成，请尽快移车，免费停留 {parking_free} 分钟',
            'parking_remind'
        )
        
        remind_sent = False
        
        while True:
            time.sleep(5)
            
            conn = sqlite3.connect('charger.db')
            cursor = conn.cursor()
            cursor.execute('SELECT status FROM sockets WHERE id = ?', (socket_id,))
            row = cursor.fetchone()
            conn.close()
            
            if not row:
                break
            
            if row[0] == '空闲':
                conn = sqlite3.connect('charger.db')
                cursor = conn.cursor()
                cursor.execute('SELECT parking_fee FROM orders WHERE id = ?', (order_id,))
                row2 = cursor.fetchone()
                parking_fee = row2[0] if row2 and row2[0] else 0
                total_fee = charge_fee + parking_fee
                
                cursor.execute('''
                    UPDATE orders 
                    SET total_fee = ?,
                        status = '待支付'
                    WHERE id = ?
                ''', (total_fee, order_id))
                conn.commit()
                conn.close()
                
                if user_id:
                    add_message(
                        user_id,
                        '充电完成',
                        f'插座 {socket_id} 充电已完成，费用 {total_fee} 元，请及时支付',
                        'charge_done'
                    )
                
                print(f'💰 订单 #{order_id} 待支付，总费用 {total_fee} 元')
                break
            
            if row[0] == '待移车':
                settings = get_settings()
                parking_free = int(settings.get('parking_free', 15))
                parking_price = settings.get('parking_price', 0.10)
                
                now = datetime.now()
                elapsed_minutes = int((now - charge_end_dt).total_seconds() / 60)
                
                if elapsed_minutes >= parking_free / 2 and not remind_sent:
                    remind_sent = True
                    add_message(
                        user_id,
                        '移车提醒',
                        f'插座 {socket_id} 免费停留时间已过半（{elapsed_minutes}/{parking_free} 分钟），请尽快移车',
                        'parking_remind'
                    )
                
                if elapsed_minutes > parking_free:
                    parking_minutes = elapsed_minutes - parking_free
                    parking_fee = round(parking_minutes * parking_price, 2)
                    
                    conn = sqlite3.connect('charger.db')
                    cursor = conn.cursor()
                    cursor.execute('''
                        UPDATE orders 
                        SET parking_fee = ?,
                            total_fee = ?
                        WHERE id = ?
                    ''', (parking_fee, charge_fee + parking_fee, order_id))
                    conn.commit()
                    conn.close()
                    
                    if parking_minutes % 5 == 0:
                        print(f'⏰ 插座 {socket_id} 占位 {parking_minutes} 分钟，占位费 {parking_fee} 元')
                else:
                    if elapsed_minutes % 1 == 0:
                        print(f'🆓 插座 {socket_id} 免费停留中 {elapsed_minutes}/{parking_free} 分钟')
                        
    except Exception as e:
        print(f'❌ 占位监控出错: {e}')
        import traceback
        traceback.print_exc()

# ==================== Flask 路由 ====================
@app.route('/')
def index():
    return render_template('login.html')

@app.route('/api/register', methods=['POST'])
def register():
    try:
        data = request.get_json()
        username = data.get('username')
        password = data.get('password')
        confirm_password = data.get('confirm_password')
        
        if not username or not password:
            return jsonify({'success': False, 'msg': '用户名和密码不能为空'})
        if len(username) < 3:
            return jsonify({'success': False, 'msg': '用户名至少3个字符'})
        if len(password) < 4:
            return jsonify({'success': False, 'msg': '密码至少4个字符'})
        if password != confirm_password:
            return jsonify({'success': False, 'msg': '两次密码输入不一致'})
        
        conn = sqlite3.connect('charger.db')
        cursor = conn.cursor()
        cursor.execute('SELECT username FROM users WHERE username = ?', (username,))
        if cursor.fetchone():
            conn.close()
            return jsonify({'success': False, 'msg': '用户名已存在'})
        
        cursor.execute('''
            INSERT INTO users (username, password, role, reservation_allowed, violation_count)
            VALUES (?, ?, ?, ?, ?)
        ''', (username, hashlib.md5(password.encode()).hexdigest(), 'user', 1, 0))
        conn.commit()
        conn.close()
        return jsonify({'success': True, 'msg': '注册成功！请登录'})
    except Exception as e:
        print(f'❌ 注册错误: {e}')
        return jsonify({'success': False, 'msg': str(e)})

@app.route('/api/login', methods=['POST'])
def login():
    data = request.get_json()
    username = data.get('username')
    password = data.get('password')
    
    conn = sqlite3.connect('charger.db')
    cursor = conn.cursor()
    cursor.execute('SELECT id, username, role FROM users WHERE username = ? AND password = ?',
                   (username, hashlib.md5(password.encode()).hexdigest()))
    user = cursor.fetchone()
    conn.close()
    
    if user:
        session['user_id'] = user[0]
        session['username'] = user[1]
        session['role'] = user[2]
        return jsonify({'success': True, 'role': user[2], 'username': user[1]})
    else:
        return jsonify({'success': False, 'msg': '用户名或密码错误'})

@app.route('/api/logout', methods=['POST'])
def logout():
    session.clear()
    return jsonify({'success': True})

@app.route('/user')
def user_page():
    if 'user_id' not in session:
        return render_template('login.html')
    return render_template('user.html', username=session.get('username'))

@app.route('/admin')
def admin_page():
    if 'user_id' not in session or session.get('role') != 'admin':
        return render_template('login.html')
    return render_template('admin.html', username=session.get('username'))

# ==================== API - 用户端 ====================
@app.route('/api/stations')
def get_stations():
    try:
        conn = sqlite3.connect('charger.db')
        cursor = conn.cursor()
        cursor.execute('SELECT id, name, address, latitude, longitude FROM stations')
        stations = cursor.fetchall()
        result = []
        for station in stations:
            cursor.execute('''
                SELECT id, socket_num, status, user_id, start_time, end_time, charge_end_time, order_id,
                       reservation_user, reservation_end_time
                FROM sockets WHERE station_id = ?
            ''', (station[0],))
            sockets = cursor.fetchall()
            socket_list = []
            for s in sockets:
                remain = 0
                parking_time = 0
                current_fee = 0
                status = s[2]
                settings = get_settings()
                charge_price = settings.get('charge_price', 0.05)
                parking_price = settings.get('parking_price', 0.10)
                parking_free = int(settings.get('parking_free', 15))
                reservation_user = s[8] or ''
                reservation_end = s[9] or ''
                
                if status == '预约':
                    try:
                        if reservation_end:
                            end_dt = datetime.strptime(reservation_end, '%Y-%m-%d %H:%M:%S')
                            remain = max(0, int((end_dt - datetime.now()).total_seconds() / 60))
                    except:
                        pass
                
                if status == '占用':
                    try:
                        start_str = s[4]
                        end_str = s[5]
                        if start_str and end_str:
                            start_dt = datetime.strptime(start_str, '%Y-%m-%d %H:%M:%S')
                            end_dt = datetime.strptime(end_str, '%Y-%m-%d %H:%M:%S')
                            elapsed = int((datetime.now() - start_dt).total_seconds() / 60)
                            elapsed = max(0, min(elapsed, (end_dt - start_dt).total_seconds() / 60))
                            current_fee = round(elapsed * charge_price, 2)
                            remain = max(0, int((end_dt - datetime.now()).total_seconds() / 60))
                    except Exception as e:
                        print(f'解析充电时间出错: {e}')
                
                if status == '待移车':
                    try:
                        charge_end_str = s[6]
                        if charge_end_str:
                            charge_end_dt = datetime.strptime(charge_end_str, '%Y-%m-%d %H:%M:%S')
                            elapsed = int((datetime.now() - charge_end_dt).total_seconds() / 60)
                            if elapsed > parking_free:
                                parking_time = elapsed - parking_free
                                current_fee = round(parking_time * parking_price, 2)
                    except Exception as e:
                        print(f'解析占位时间出错: {e}')
                
                socket_list.append({
                    'id': s[0],
                    'num': s[1],
                    'status': status,
                    'user': s[3] or '',
                    'remain_minutes': remain,
                    'parking_minutes': parking_time,
                    'current_fee': current_fee,
                    'order_id': s[7],
                    'reservation_user': reservation_user,
                    'reservation_end': reservation_end
                })
            result.append({
                'id': station[0],
                'name': station[1],
                'address': station[2],
                'latitude': station[3] or 0,
                'longitude': station[4] or 0,
                'sockets': socket_list
            })
        conn.close()
        return jsonify(result)
    except Exception as e:
        print(f'❌ API错误: {e}')
        return jsonify([])

@app.route('/api/ai_query', methods=['POST'])
def ai_query():
    try:
        data = request.get_json()
        query = data.get('query', '').strip()
        
        if not query:
            return jsonify({'success': False, 'msg': '请输入问题'})
        
        response = ''
        
        if '空桩' in query or '空闲' in query or '有空' in query or '空位' in query:
            conn = sqlite3.connect('charger.db')
            cursor = conn.cursor()
            cursor.execute('''
                SELECT st.name, s.socket_num 
                FROM sockets s
                JOIN stations st ON s.station_id = st.id
                WHERE s.status = '空闲'
            ''')
            free_sockets = cursor.fetchall()
            conn.close()
            
            if free_sockets:
                response = '✅ 当前空闲插座：\n'
                for fs in free_sockets:
                    response += f'  • {fs[0]} - {fs[1]}\n'
            else:
                response = '❌ 当前暂无空闲插座，请稍后再试'
        
        elif '收费' in query or '价格' in query or '费用' in query or '多少钱' in query:
            settings = get_settings()
            charge_price = settings.get('charge_price', 0.05)
            parking_price = settings.get('parking_price', 0.10)
            parking_free = int(settings.get('parking_free', 15))
            response = f'''💰 收费标准：
• 充电费：{charge_price * 60:.2f} 元/小时（{charge_price} 元/分钟）
• 免费停留：{parking_free} 分钟
• 占位费：{parking_price * 60:.2f} 元/小时（{parking_price} 元/分钟）'''
        
        elif '预约' in query:
            settings = get_settings()
            max_reserve = int(settings.get('max_reserve_minutes', 120))
            response = f'📅 预约规则：\n• 最大预约时长：{max_reserve} 分钟\n• 超时未充电自动释放，并记录违约\n• 违约 {MAX_VIOLATIONS} 次将暂停预约权限'
        
        elif '帮助' in query or '功能' in query or '怎么用' in query:
            response = '''📖 使用帮助：
1. 🔍 搜索插座：输入桩号（如 A01）快速充电
2. 📅 预约插座：自定义预约时长
3. 💬 问询：输入关键词查询空闲/收费/预约
4. 🔔 消息：查看充电完成和预约超时通知'''
        
        else:
            response = '❓ 暂未理解您的问题，试试输入：\n• "有空桩吗" - 查询空闲插座\n• "怎么收费" - 查看收费标准\n• "预约规则" - 查看预约说明\n• "帮助" - 查看使用指南'
        
        return jsonify({'success': True, 'response': response})
    except Exception as e:
        print(f'❌ AI问询错误: {e}')
        return jsonify({'success': False, 'msg': str(e)})

@app.route('/api/search_socket', methods=['POST'])
def search_socket():
    try:
        data = request.get_json()
        query = data.get('query', '').strip().upper()
        
        if not query:
            return jsonify({'success': False, 'msg': '请输入桩号'})
        
        conn = sqlite3.connect('charger.db')
        cursor = conn.cursor()
        cursor.execute('''
            SELECT s.id, s.socket_num, s.status, st.name, s.user_id
            FROM sockets s
            JOIN stations st ON s.station_id = st.id
            WHERE s.socket_num LIKE ?
        ''', ('%' + query + '%',))
        results = cursor.fetchall()
        conn.close()
        
        if not results:
            return jsonify({'success': False, 'msg': f'未找到桩号 "{query}"'})
        
        socket_list = []
        for r in results:
            status_text = '空闲'
            if r[2] == '占用':
                status_text = f'占用中（{r[3] or "用户"}）'
            elif r[2] == '预约':
                status_text = '已预约'
            elif r[2] == '待移车':
                status_text = '待移车'
            
            socket_list.append({
                'id': r[0],
                'num': r[1],
                'status': r[2],
                'status_text': status_text,
                'station': r[3],
                'user': r[4] or ''
            })
        
        return jsonify({'success': True, 'sockets': socket_list})
    except Exception as e:
        print(f'❌ 搜索错误: {e}')
        return jsonify({'success': False, 'msg': str(e)})

@app.route('/api/reserve', methods=['POST'])
def reserve_socket():
    try:
        data = request.get_json()
        socket_id = data.get('socket_id')
        user_id = data.get('user_id')
        duration = data.get('duration', 30)
        
        settings = get_settings()
        max_reserve = int(settings.get('max_reserve_minutes', 120))
        
        if duration < 1:
            return jsonify({'success': False, 'msg': '预约时长至少1分钟'})
        if duration > max_reserve:
            return jsonify({'success': False, 'msg': f'预约时长不能超过 {max_reserve} 分钟'})
        
        conn = sqlite3.connect('charger.db')
        cursor = conn.cursor()
        cursor.execute('SELECT reservation_allowed, violation_count FROM users WHERE username = ?', (user_id,))
        user = cursor.fetchone()
        if not user:
            conn.close()
            return jsonify({'success': False, 'msg': '用户不存在'})
        if user[0] == 0:
            conn.close()
            return jsonify({'success': False, 'msg': f'预约权限已暂停（违约 {user[1]} 次）'})
        
        cursor.execute('SELECT status FROM sockets WHERE id = ?', (socket_id,))
        row = cursor.fetchone()
        conn.close()
        if not row:
            return jsonify({'success': False, 'msg': '插座不存在'})
        if row[0] != '空闲':
            return jsonify({'success': False, 'msg': f'插座当前状态为 {row[0]}，无法预约'})
        
        reservation_time = datetime.now()
        end_time = reservation_time + timedelta(minutes=duration)
        
        conn = sqlite3.connect('charger.db')
        cursor = conn.cursor()
        cursor.execute('''
            INSERT INTO reservations (socket_id, user_id, reservation_time, end_time, status)
            VALUES (?, ?, ?, ?, ?)
        ''', (socket_id, user_id, reservation_time.strftime('%Y-%m-%d %H:%M:%S'),
              end_time.strftime('%Y-%m-%d %H:%M:%S'), '待使用'))
        cursor.execute('''
            UPDATE sockets 
            SET status = '预约', reservation_user = ?, 
                reservation_time = ?, reservation_end_time = ?
            WHERE id = ?
        ''', (user_id, reservation_time.strftime('%Y-%m-%d %H:%M:%S'),
              end_time.strftime('%Y-%m-%d %H:%M:%S'), socket_id))
        conn.commit()
        conn.close()
        return jsonify({'success': True, 'msg': f'预约成功！请在 {duration} 分钟内开始充电'})
    except Exception as e:
        print(f'❌ 预约错误: {e}')
        return jsonify({'success': False, 'msg': str(e)})

@app.route('/api/cancel_reservation_by_id', methods=['POST'])
def cancel_reservation_by_id():
    try:
        data = request.get_json()
        reservation_id = data.get('reservation_id')
        username = session.get('username')
        if not username:
            return jsonify({'success': False, 'msg': '未登录'})
        
        conn = sqlite3.connect('charger.db')
        cursor = conn.cursor()
        cursor.execute('SELECT socket_id, user_id FROM reservations WHERE id = ? AND status = "待使用"', (reservation_id,))
        row = cursor.fetchone()
        if not row:
            conn.close()
            return jsonify({'success': False, 'msg': '预约不存在或已失效'})
        if row[1] != username:
            conn.close()
            return jsonify({'success': False, 'msg': '无权操作此预约'})
        socket_id = row[0]
        cursor.execute('UPDATE reservations SET status = "已取消" WHERE id = ?', (reservation_id,))
        cursor.execute('''
            UPDATE sockets 
            SET status = '空闲', reservation_user = NULL, 
                reservation_time = NULL, reservation_end_time = NULL
            WHERE id = ?
        ''', (socket_id,))
        conn.commit()
        conn.close()
        return jsonify({'success': True, 'msg': '预约已取消'})
    except Exception as e:
        print(f'❌ 取消预约错误: {e}')
        return jsonify({'success': False, 'msg': str(e)})

@app.route('/api/start_charge', methods=['POST'])
def start_charge():
    try:
        data = request.get_json()
        socket_id = data.get('socket_id')
        duration = data.get('duration', 60)
        user_id = data.get('user_id', 'user_001')
        
        conn = sqlite3.connect('charger.db')
        cursor = conn.cursor()
        cursor.execute('SELECT status FROM sockets WHERE id = ?', (socket_id,))
        row = cursor.fetchone()
        if not row:
            conn.close()
            return jsonify({'success': False, 'msg': '插座不存在'})
        if row[0] not in ['空闲', '预约']:
            conn.close()
            return jsonify({'success': False, 'msg': f'插座当前状态为 {row[0]}，无法充电'})
        
        if row[0] == '预约':
            cursor.execute('SELECT reservation_user FROM sockets WHERE id = ?', (socket_id,))
            res_user = cursor.fetchone()
            if res_user and res_user[0] != user_id:
                conn.close()
                return jsonify({'success': False, 'msg': '此插座已被其他用户预约'})
        
        start_time_str = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        end_time_str = (datetime.now() + timedelta(minutes=duration)).strftime('%Y-%m-%d %H:%M:%S')
        
        cursor.execute('''
            INSERT INTO orders (socket_id, user_id, start_time, end_time, duration_minutes, status, payment_status)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        ''', (socket_id, user_id, start_time_str, end_time_str, duration, '充电中', '未支付'))
        order_id = cursor.lastrowid
        
        cursor.execute('''
            UPDATE sockets 
            SET status = '占用', user_id = ?, start_time = ?, end_time = ?, order_id = ?,
                reservation_user = NULL, reservation_time = NULL, reservation_end_time = NULL
            WHERE id = ?
        ''', (user_id, start_time_str, end_time_str, order_id, socket_id))
        cursor.execute('''
            UPDATE reservations 
            SET status = '已使用'
            WHERE socket_id = ? AND user_id = ? AND status = '待使用'
        ''', (socket_id, user_id))
        conn.commit()
        conn.close()
        
        thread = threading.Thread(target=charge_worker, args=(socket_id, duration, user_id, order_id))
        thread.daemon = True
        thread.start()
        
        settings = get_settings()
        charge_price = settings.get('charge_price', 0.05)
        estimated_fee = round(duration * charge_price, 2)
        return jsonify({'success': True, 'msg': f'开始充电，预计 {duration} 分钟后完成，预估费用 {estimated_fee} 元'})
    except Exception as e:
        print(f'❌ 充电启动错误: {e}')
        return jsonify({'success': False, 'msg': str(e)})

@app.route('/api/start_from_reservation', methods=['POST'])
def start_from_reservation():
    try:
        data = request.get_json()
        socket_id = data.get('socket_id')
        duration = data.get('duration', 60)
        username = session.get('username')
        if not username:
            return jsonify({'success': False, 'msg': '未登录'})
        
        conn = sqlite3.connect('charger.db')
        cursor = conn.cursor()
        cursor.execute('SELECT status, reservation_user FROM sockets WHERE id = ?', (socket_id,))
        row = cursor.fetchone()
        if not row:
            conn.close()
            return jsonify({'success': False, 'msg': '插座不存在'})
        if row[0] != '预约' or row[1] != username:
            conn.close()
            return jsonify({'success': False, 'msg': '此插座未被您预约'})
        
        start_time_str = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        end_time_str = (datetime.now() + timedelta(minutes=duration)).strftime('%Y-%m-%d %H:%M:%S')
        
        cursor.execute('''
            INSERT INTO orders (socket_id, user_id, start_time, end_time, duration_minutes, status, payment_status)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        ''', (socket_id, username, start_time_str, end_time_str, duration, '充电中', '未支付'))
        order_id = cursor.lastrowid
        
        cursor.execute('''
            UPDATE sockets 
            SET status = '占用', user_id = ?, start_time = ?, end_time = ?, order_id = ?,
                reservation_user = NULL, reservation_time = NULL, reservation_end_time = NULL
            WHERE id = ?
        ''', (username, start_time_str, end_time_str, order_id, socket_id))
        cursor.execute('''
            UPDATE reservations 
            SET status = '已使用'
            WHERE socket_id = ? AND user_id = ? AND status = '待使用'
        ''', (socket_id, username))
        conn.commit()
        conn.close()
        
        thread = threading.Thread(target=charge_worker, args=(socket_id, duration, username, order_id))
        thread.daemon = True
        thread.start()
        
        settings = get_settings()
        charge_price = settings.get('charge_price', 0.05)
        estimated_fee = round(duration * charge_price, 2)
        return jsonify({'success': True, 'msg': f'开始充电，预估费用 {estimated_fee} 元'})
    except Exception as e:
        print(f'❌ 从预约充电错误: {e}')
        return jsonify({'success': False, 'msg': str(e)})

@app.route('/api/stop_charge', methods=['POST'])
def stop_charge():
    try:
        data = request.get_json()
        socket_id = data.get('socket_id')
        
        conn = sqlite3.connect('charger.db')
        cursor = conn.cursor()
        cursor.execute('SELECT status, order_id, start_time, user_id FROM sockets WHERE id = ?', (socket_id,))
        row = cursor.fetchone()
        conn.close()
        
        if not row:
            return jsonify({'success': False, 'msg': '插座不存在'})
        
        if row[0] != '占用':
            return jsonify({'success': False, 'msg': f'插座当前状态为 {row[0]}，无法停止'})
        
        start_time = datetime.strptime(row[2], '%Y-%m-%d %H:%M:%S')
        elapsed_minutes = (datetime.now() - start_time).total_seconds() / 60
        actual_duration = round(elapsed_minutes, 1)
        
        settings = get_settings()
        charge_price = settings.get('charge_price', 0.05)
        charge_fee = round(actual_duration * charge_price, 2)
        
        conn = sqlite3.connect('charger.db')
        cursor = conn.cursor()
        cursor.execute('''
            UPDATE orders 
            SET status = '待支付',
                actual_duration_minutes = ?,
                charge_fee = ?,
                total_fee = ?,
                payment_status = '未支付',
                actual_end_time = ?
            WHERE id = ?
        ''', (actual_duration, charge_fee, charge_fee, datetime.now().strftime('%Y-%m-%d %H:%M:%S'), row[1]))
        
        cursor.execute('''
            UPDATE sockets 
            SET status = '空闲', user_id = NULL, start_time = NULL, 
                end_time = NULL, charge_end_time = NULL, actual_end_time = ?, order_id = NULL
            WHERE id = ?
        ''', (datetime.now().strftime('%Y-%m-%d %H:%M:%S'), socket_id))
        conn.commit()
        conn.close()
        
        stop_charging_flags[socket_id] = True
        
        if row[3]:
            add_message(
                row[3],
                '充电已中断',
                f'插座 {socket_id} 充电已停止，实际充电 {actual_duration} 分钟，费用 {charge_fee} 元，请完成支付',
                'charge_stopped'
            )
        
        return jsonify({'success': True, 'msg': f'已停止充电，实际充电 {actual_duration} 分钟，费用 {charge_fee} 元，请完成支付'})
    except Exception as e:
        print(f'❌ 停止充电错误: {e}')
        return jsonify({'success': False, 'msg': str(e)})

@app.route('/api/move_car', methods=['POST'])
def move_car():
    try:
        data = request.get_json()
        socket_id = data.get('socket_id')
        conn = sqlite3.connect('charger.db')
        cursor = conn.cursor()
        cursor.execute('SELECT status, order_id FROM sockets WHERE id = ?', (socket_id,))
        row = cursor.fetchone()
        if not row:
            conn.close()
            return jsonify({'success': False, 'msg': '插座不存在'})
        if row[0] != '待移车':
            conn.close()
            return jsonify({'success': False, 'msg': f'状态为 {row[0]}，无法移车'})
        order_id = row[1]
        cursor.execute('SELECT charge_fee, parking_fee FROM orders WHERE id = ?', (order_id,))
        order = cursor.fetchone()
        if order:
            total_fee = (order[0] or 0) + (order[1] or 0)
            cursor.execute('''
                UPDATE orders 
                SET status = '待支付',
                    total_fee = ?
                WHERE id = ?
            ''', (total_fee, order_id))
        cursor.execute('''
            UPDATE sockets 
            SET status = '空闲', user_id = NULL, start_time = NULL, 
                end_time = NULL, charge_end_time = NULL, actual_end_time = NULL, order_id = NULL
            WHERE id = ?
        ''', (socket_id,))
        conn.commit()
        conn.close()
        return jsonify({'success': True, 'msg': '移车成功！请完成支付'})
    except Exception as e:
        print(f'❌ 移车错误: {e}')
        return jsonify({'success': False, 'msg': str(e)})

@app.route('/api/pay_order', methods=['POST'])
def pay_order():
    try:
        data = request.get_json()
        order_id = data.get('order_id')
        username = session.get('username')
        if not username:
            return jsonify({'success': False, 'msg': '未登录'})
        
        conn = sqlite3.connect('charger.db')
        cursor = conn.cursor()
        cursor.execute('SELECT user_id, status, payment_status FROM orders WHERE id = ?', (order_id,))
        order = cursor.fetchone()
        if not order:
            conn.close()
            return jsonify({'success': False, 'msg': '订单不存在'})
        if order[0] != username:
            conn.close()
            return jsonify({'success': False, 'msg': '无权操作此订单'})
        if order[1] != '待支付':
            conn.close()
            return jsonify({'success': False, 'msg': f'当前状态为 {order[1]}，无法支付'})
        if order[2] == '已支付':
            conn.close()
            return jsonify({'success': False, 'msg': '订单已支付'})
        
        cursor.execute('''
            UPDATE orders 
            SET payment_status = '已支付',
                status = '已完成'
            WHERE id = ?
        ''', (order_id,))
        conn.commit()
        conn.close()
        return jsonify({'success': True, 'msg': '支付成功！'})
    except Exception as e:
        print(f'❌ 支付错误: {e}')
        return jsonify({'success': False, 'msg': str(e)})

@app.route('/api/skip_payment', methods=['POST'])
def skip_payment():
    try:
        data = request.get_json()
        order_id = data.get('order_id')
        username = session.get('username')
        if not username:
            return jsonify({'success': False, 'msg': '未登录'})
        
        conn = sqlite3.connect('charger.db')
        cursor = conn.cursor()
        cursor.execute('SELECT user_id, status FROM orders WHERE id = ?', (order_id,))
        order = cursor.fetchone()
        if not order:
            conn.close()
            return jsonify({'success': False, 'msg': '订单不存在'})
        if order[0] != username:
            conn.close()
            return jsonify({'success': False, 'msg': '无权操作此订单'})
        
        return jsonify({'success': True, 'msg': '已暂不支付，可随时在订单中完成支付'})
    except Exception as e:
        print(f'❌ 暂不支付错误: {e}')
        return jsonify({'success': False, 'msg': str(e)})

@app.route('/api/orders')
def get_orders():
    username = session.get('username')
    if not username:
        return jsonify([])
    try:
        conn = sqlite3.connect('charger.db')
        cursor = conn.cursor()
        cursor.execute('''
            SELECT id, socket_id, user_id, start_time, end_time, actual_end_time,
                   duration_minutes, actual_duration_minutes,
                   charge_fee, parking_fee, total_fee, status, payment_status
            FROM orders 
            WHERE user_id = ?
            ORDER BY id DESC LIMIT 20
        ''', (username,))
        orders = cursor.fetchall()
        conn.close()
        result = []
        for o in orders:
            charge_fee = o[8] or 0
            total_fee = o[10] or 0
            if o[11] == '充电中':
                conn2 = sqlite3.connect('charger.db')
                cursor2 = conn2.cursor()
                cursor2.execute('SELECT start_time FROM sockets WHERE order_id = ?', (o[0],))
                row = cursor2.fetchone()
                conn2.close()
                if row and row[0]:
                    try:
                        start_dt = datetime.strptime(row[0], '%Y-%m-%d %H:%M:%S')
                        elapsed = int((datetime.now() - start_dt).total_seconds() / 60)
                        settings = get_settings()
                        charge_price = settings.get('charge_price', 0.05)
                        charge_fee = round(elapsed * charge_price, 2)
                        total_fee = charge_fee
                    except:
                        pass
            result.append({
                'id': o[0],
                'socket_id': o[1],
                'user': o[2],
                'start': o[3],
                'end': o[4],
                'actual_end': o[5] or '',
                'duration': o[6],
                'actual_duration': o[7] or 0,
                'charge_fee': charge_fee,
                'parking_fee': o[9] or 0,
                'total_fee': total_fee,
                'status': o[11],
                'payment_status': o[12] or '未支付'
            })
        return jsonify(result)
    except Exception as e:
        print(f'❌ 订单错误: {e}')
        return jsonify([])

@app.route('/api/order_detail/<int:order_id>')
def get_order_detail(order_id):
    try:
        conn = sqlite3.connect('charger.db')
        cursor = conn.cursor()
        cursor.execute('''
            SELECT id, socket_id, user_id, start_time, end_time, actual_end_time,
                   duration_minutes, actual_duration_minutes,
                   charge_fee, parking_fee, total_fee, status, payment_status
            FROM orders WHERE id = ?
        ''', (order_id,))
        order = cursor.fetchone()
        conn.close()
        if not order:
            return jsonify({'success': False, 'msg': '订单不存在'})
        
        charge_fee = order[8] or 0
        total_fee = order[10] or 0
        actual_duration = order[7] or 0
        if order[11] == '充电中':
            conn2 = sqlite3.connect('charger.db')
            cursor2 = conn2.cursor()
            cursor2.execute('SELECT start_time FROM sockets WHERE order_id = ?', (order_id,))
            row = cursor2.fetchone()
            conn2.close()
            if row and row[0]:
                try:
                    start_dt = datetime.strptime(row[0], '%Y-%m-%d %H:%M:%S')
                    elapsed = int((datetime.now() - start_dt).total_seconds() / 60)
                    settings = get_settings()
                    charge_price = settings.get('charge_price', 0.05)
                    charge_fee = round(elapsed * charge_price, 2)
                    total_fee = charge_fee
                    actual_duration = round(elapsed, 1)
                except:
                    pass
        
        return jsonify({
            'success': True,
            'order': {
                'id': order[0],
                'socket_id': order[1],
                'user': order[2],
                'start': order[3],
                'end': order[4],
                'actual_end': order[5] or '',
                'duration': order[6],
                'actual_duration': actual_duration,
                'charge_fee': charge_fee,
                'parking_fee': order[9] or 0,
                'total_fee': total_fee,
                'status': order[11],
                'payment_status': order[12] or '未支付'
            }
        })
    except Exception as e:
        print(f'❌ 订单详情错误: {e}')
        return jsonify({'success': False, 'msg': str(e)})

@app.route('/api/reservations')
def get_reservations():
    username = session.get('username')
    if not username:
        return jsonify({'success': False, 'msg': '未登录'})
    try:
        conn = sqlite3.connect('charger.db')
        cursor = conn.cursor()
        cursor.execute('''
            SELECT r.id, r.socket_id, s.socket_num, st.name, 
                   r.reservation_time, r.end_time, r.status,
                   s.status as socket_status
            FROM reservations r
            JOIN sockets s ON r.socket_id = s.id
            JOIN stations st ON s.station_id = st.id
            WHERE r.user_id = ? AND r.status = '待使用'
            ORDER BY r.reservation_time DESC
        ''', (username,))
        reservations = cursor.fetchall()
        conn.close()
        result = []
        now = datetime.now()
        for r in reservations:
            end_time = datetime.strptime(r[5], '%Y-%m-%d %H:%M:%S')
            remain_minutes = max(0, int((end_time - now).total_seconds() / 60))
            result.append({
                'id': r[0],
                'socket_id': r[1],
                'socket_num': r[2],
                'station_name': r[3],
                'reservation_time': r[4],
                'end_time': r[5],
                'status': r[6],
                'socket_status': r[7],
                'remain_minutes': remain_minutes
            })
        return jsonify({'success': True, 'reservations': result})
    except Exception as e:
        print(f'❌ 获取预约列表错误: {e}')
        return jsonify({'success': False, 'msg': str(e)})

@app.route('/api/user_info')
def get_user_info():
    username = session.get('username')
    if not username:
        return jsonify({'success': False, 'msg': '未登录'})
    conn = sqlite3.connect('charger.db')
    cursor = conn.cursor()
    cursor.execute('SELECT reservation_allowed, violation_count FROM users WHERE username = ?', (username,))
    user = cursor.fetchone()
    conn.close()
    if user:
        return jsonify({
            'success': True,
            'reservation_allowed': user[0] == 1,
            'violation_count': user[1],
            'max_violations': MAX_VIOLATIONS
        })
    return jsonify({'success': False, 'msg': '用户不存在'})

@app.route('/api/messages')
def get_messages():
    username = session.get('username')
    if not username:
        return jsonify({'success': False, 'msg': '未登录'})
    try:
        conn = sqlite3.connect('charger.db')
        cursor = conn.cursor()
        cursor.execute('''
            SELECT id, user_id, title, content, type, is_read, created_at
            FROM messages
            WHERE user_id = ?
            ORDER BY created_at DESC
            LIMIT 50
        ''', (username,))
        messages = cursor.fetchall()
        conn.close()
        result = []
        for m in messages:
            result.append({
                'id': m[0],
                'user_id': m[1],
                'title': m[2],
                'content': m[3],
                'type': m[4],
                'is_read': m[5] == 1,
                'created_at': m[6]
            })
        return jsonify({'success': True, 'messages': result})
    except Exception as e:
        print(f'❌ 获取消息错误: {e}')
        return jsonify({'success': False, 'msg': str(e)})

@app.route('/api/messages/unread_count')
def get_unread_count():
    username = session.get('username')
    if not username:
        return jsonify({'success': False, 'msg': '未登录'})
    try:
        conn = sqlite3.connect('charger.db')
        cursor = conn.cursor()
        cursor.execute('SELECT COUNT(*) FROM messages WHERE user_id = ? AND is_read = 0', (username,))
        count = cursor.fetchone()[0]
        conn.close()
        return jsonify({'success': True, 'count': count})
    except Exception as e:
        print(f'❌ 获取未读消息错误: {e}')
        return jsonify({'success': False, 'msg': str(e)})

@app.route('/api/messages/mark_read', methods=['POST'])
def mark_message_read():
    try:
        data = request.get_json()
        message_id = data.get('message_id')
        username = session.get('username')
        if not username:
            return jsonify({'success': False, 'msg': '未登录'})
        conn = sqlite3.connect('charger.db')
        cursor = conn.cursor()
        if message_id:
            cursor.execute('UPDATE messages SET is_read = 1 WHERE id = ? AND user_id = ?', (message_id, username))
        else:
            cursor.execute('UPDATE messages SET is_read = 1 WHERE user_id = ?', (username,))
        conn.commit()
        conn.close()
        return jsonify({'success': True})
    except Exception as e:
        print(f'❌ 标记已读错误: {e}')
        return jsonify({'success': False, 'msg': str(e)})

@app.route('/api/settings')
def get_settings_api():
    settings = get_settings()
    return jsonify(settings)

@app.route('/api/update_settings', methods=['POST'])
def update_settings_api():
    if session.get('role') != 'admin':
        return jsonify({'success': False, 'msg': '权限不足'})
    data = request.get_json()
    charge_price = data.get('charge_price')
    parking_price = data.get('parking_price')
    parking_free = data.get('parking_free')
    max_reserve_minutes = data.get('max_reserve_minutes')
    if charge_price is not None:
        update_setting('charge_price', float(charge_price))
    if parking_price is not None:
        update_setting('parking_price', float(parking_price))
    if parking_free is not None:
        update_setting('parking_free', int(parking_free))
    if max_reserve_minutes is not None:
        update_setting('max_reserve_minutes', int(max_reserve_minutes))
    return jsonify({'success': True, 'msg': '设置已更新'})

# ==================== API - 管理员端 ====================
@app.route('/api/admin_sockets')
def admin_sockets():
    if session.get('role') != 'admin':
        return jsonify({'success': False, 'msg': '权限不足'})
    conn = sqlite3.connect('charger.db')
    cursor = conn.cursor()
    cursor.execute('''
        SELECT s.id, st.name, s.socket_num, s.status, s.user_id, s.start_time, s.end_time, s.order_id,
               s.reservation_user, s.reservation_end_time
        FROM sockets s
        JOIN stations st ON s.station_id = st.id
        ORDER BY s.id
    ''')
    sockets = cursor.fetchall()
    conn.close()
    result = []
    for s in sockets:
        result.append({
            'id': s[0],
            'station': s[1],
            'num': s[2],
            'status': s[3],
            'user': s[4] or '',
            'start_time': s[5] or '',
            'end_time': s[6] or '',
            'order_id': s[7],
            'reservation_user': s[8] or '',
            'reservation_end': s[9] or ''
        })
    return jsonify(result)

@app.route('/api/admin_update_socket', methods=['POST'])
def admin_update_socket():
    if session.get('role') != 'admin':
        return jsonify({'success': False, 'msg': '权限不足'})
    data = request.get_json()
    socket_id = data.get('socket_id')
    status = data.get('status')
    conn = sqlite3.connect('charger.db')
    cursor = conn.cursor()
    cursor.execute('SELECT status, order_id FROM sockets WHERE id = ?', (socket_id,))
    row = cursor.fetchone()
    if status == '空闲':
        if row and row[1]:
            cursor.execute('''
                UPDATE orders 
                SET status = '已完成',
                    payment_status = '已支付',
                    total_fee = charge_fee + parking_fee
                WHERE id = ?
            ''', (row[1],))
        cursor.execute('''
            UPDATE sockets 
            SET status = '空闲', user_id = NULL, start_time = NULL, 
                end_time = NULL, charge_end_time = NULL, actual_end_time = NULL, 
                order_id = NULL, reservation_user = NULL,
                reservation_time = NULL, reservation_end_time = NULL
            WHERE id = ?
        ''', (socket_id,))
    else:
        cursor.execute('UPDATE sockets SET status = ? WHERE id = ?', (status, socket_id))
    conn.commit()
    conn.close()
    return jsonify({'success': True, 'msg': '状态已更新'})

@app.route('/api/admin_reset_socket', methods=['POST'])
def admin_reset_socket():
    if session.get('role') != 'admin':
        return jsonify({'success': False, 'msg': '权限不足'})
    data = request.get_json()
    socket_id = data.get('socket_id')
    conn = sqlite3.connect('charger.db')
    cursor = conn.cursor()
    cursor.execute('''
        UPDATE sockets 
        SET status = '空闲', user_id = NULL, start_time = NULL, 
            end_time = NULL, charge_end_time = NULL, actual_end_time = NULL, 
            order_id = NULL, reservation_user = NULL,
            reservation_time = NULL, reservation_end_time = NULL
        WHERE id = ?
    ''', (socket_id,))
    conn.commit()
    conn.close()
    return jsonify({'success': True, 'msg': '插座已重置'})

@app.route('/api/admin_stations')
def admin_stations():
    if session.get('role') != 'admin':
        return jsonify({'success': False, 'msg': '权限不足'})
    conn = sqlite3.connect('charger.db')
    cursor = conn.cursor()
    cursor.execute('SELECT id, name, address, latitude, longitude FROM stations')
    stations = cursor.fetchall()
    conn.close()
    # 获取每个站点的插座数量
    result = []
    for s in stations:
        cursor2 = conn.cursor()
        cursor2.execute('SELECT COUNT(*) FROM sockets WHERE station_id = ?', (s[0],))
        count = cursor2.fetchone()[0]
        cursor2.close()
        result.append({
            'id': s[0],
            'name': s[1],
            'address': s[2] or '',
            'latitude': s[3] or 0,
            'longitude': s[4] or 0,
            'socket_count': count
        })
    conn.close()
    return jsonify(result)

@app.route('/api/admin_add_station', methods=['POST'])
def admin_add_station():
    if session.get('role') != 'admin':
        return jsonify({'success': False, 'msg': '权限不足'})
    data = request.get_json()
    name = data.get('name', '').strip()
    address = data.get('address', '').strip()
    latitude = data.get('latitude', 0)
    longitude = data.get('longitude', 0)
    socket_count = data.get('socket_count', 3)
    
    if not name:
        return jsonify({'success': False, 'msg': '站点名称不能为空'})
    if socket_count < 1:
        socket_count = 1
    if socket_count > 20:
        socket_count = 20
    
    conn = sqlite3.connect('charger.db')
    cursor = conn.cursor()
    cursor.execute('''
        INSERT INTO stations (name, address, latitude, longitude)
        VALUES (?, ?, ?, ?)
    ''', (name, address, latitude, longitude))
    station_id = cursor.lastrowid
    
    for i in range(socket_count):
        socket_num = chr(65 + i) + str(station_id).zfill(2)
        cursor.execute('''
            INSERT INTO sockets (station_id, socket_num, status)
            VALUES (?, ?, ?)
        ''', (station_id, socket_num, '空闲'))
    
    conn.commit()
    conn.close()
    return jsonify({'success': True, 'msg': f'站点 "{name}" 已添加，包含 {socket_count} 个插座'})

@app.route('/api/admin_delete_station', methods=['POST'])
def admin_delete_station():
    if session.get('role') != 'admin':
        return jsonify({'success': False, 'msg': '权限不足'})
    data = request.get_json()
    station_id = data.get('station_id')
    
    conn = sqlite3.connect('charger.db')
    cursor = conn.cursor()
    cursor.execute('SELECT id FROM stations WHERE id = ?', (station_id,))
    if not cursor.fetchone():
        conn.close()
        return jsonify({'success': False, 'msg': '站点不存在'})
    
    cursor.execute('DELETE FROM sockets WHERE station_id = ?', (station_id,))
    cursor.execute('DELETE FROM stations WHERE id = ?', (station_id,))
    conn.commit()
    conn.close()
    return jsonify({'success': True, 'msg': '站点已删除'})

@app.route('/api/admin_orders')
def admin_orders():
    if session.get('role') != 'admin':
        return jsonify({'success': False, 'msg': '权限不足'})
    conn = sqlite3.connect('charger.db')
    cursor = conn.cursor()
    cursor.execute('''
        SELECT id, socket_id, user_id, start_time, end_time, actual_end_time,
               duration_minutes, actual_duration_minutes,
               charge_fee, parking_fee, total_fee, status, payment_status
        FROM orders ORDER BY id DESC
    ''')
    orders = cursor.fetchall()
    conn.close()
    result = []
    for o in orders:
        charge_fee = o[8] or 0
        total_fee = o[10] or 0
        if o[11] == '充电中':
            conn2 = sqlite3.connect('charger.db')
            cursor2 = conn2.cursor()
            cursor2.execute('SELECT start_time FROM sockets WHERE order_id = ?', (o[0],))
            row = cursor2.fetchone()
            conn2.close()
            if row and row[0]:
                try:
                    start_dt = datetime.strptime(row[0], '%Y-%m-%d %H:%M:%S')
                    elapsed = int((datetime.now() - start_dt).total_seconds() / 60)
                    settings = get_settings()
                    charge_price = settings.get('charge_price', 0.05)
                    charge_fee = round(elapsed * charge_price, 2)
                    total_fee = charge_fee
                except:
                    pass
        result.append({
            'id': o[0],
            'socket_id': o[1],
            'user': o[2],
            'start': o[3],
            'end': o[4],
            'actual_end': o[5] or '',
            'duration': o[6],
            'actual_duration': o[7] or 0,
            'charge_fee': charge_fee,
            'parking_fee': o[9] or 0,
            'total_fee': total_fee,
            'status': o[11],
            'payment_status': o[12] or '未支付'
        })
    return jsonify(result)

@app.route('/api/admin_unpaid_orders')
def admin_unpaid_orders():
    if session.get('role') != 'admin':
        return jsonify({'success': False, 'msg': '权限不足'})
    conn = sqlite3.connect('charger.db')
    cursor = conn.cursor()
    cursor.execute('''
        SELECT id, socket_id, user_id, start_time, end_time, actual_end_time,
               duration_minutes, actual_duration_minutes,
               charge_fee, parking_fee, total_fee, status, payment_status
        FROM orders 
        WHERE status = '待支付' AND payment_status = '未支付'
        ORDER BY id DESC
    ''')
    orders = cursor.fetchall()
    conn.close()
    result = []
    for o in orders:
        result.append({
            'id': o[0],
            'socket_id': o[1],
            'user': o[2],
            'start': o[3],
            'end': o[4],
            'actual_end': o[5] or '',
            'duration': o[6],
            'actual_duration': o[7] or 0,
            'charge_fee': o[8] or 0,
            'parking_fee': o[9] or 0,
            'total_fee': o[10] or 0,
            'status': o[11],
            'payment_status': o[12] or '未支付'
        })
    return jsonify(result)

@app.route('/api/admin_users_with_unpaid')
def admin_users_with_unpaid():
    if session.get('role') != 'admin':
        return jsonify({'success': False, 'msg': '权限不足'})
    conn = sqlite3.connect('charger.db')
    cursor = conn.cursor()
    cursor.execute('''
        SELECT DISTINCT user_id, COUNT(*) as unpaid_count
        FROM orders 
        WHERE status = '待支付' AND payment_status = '未支付'
        GROUP BY user_id
        ORDER BY unpaid_count DESC
    ''')
    users = cursor.fetchall()
    conn.close()
    result = []
    for u in users:
        result.append({
            'username': u[0],
            'unpaid_count': u[1]
        })
    return jsonify(result)

@app.route('/api/admin_reservations')
def admin_reservations():
    if session.get('role') != 'admin':
        return jsonify({'success': False, 'msg': '权限不足'})
    conn = sqlite3.connect('charger.db')
    cursor = conn.cursor()
    cursor.execute('''
        SELECT r.id, r.socket_id, s.socket_num, st.name, r.user_id,
               r.reservation_time, r.end_time, r.status, r.violation
        FROM reservations r
        JOIN sockets s ON r.socket_id = s.id
        JOIN stations st ON s.station_id = st.id
        ORDER BY r.reservation_time DESC
    ''')
    reservations = cursor.fetchall()
    conn.close()
    result = []
    for r in reservations:
        result.append({
            'id': r[0],
            'socket_id': r[1],
            'socket_num': r[2],
            'station_name': r[3],
            'user_id': r[4],
            'reservation_time': r[5],
            'end_time': r[6],
            'status': r[7],
            'violation': r[8] == 1
        })
    return jsonify(result)

@app.route('/api/admin_users')
def admin_users():
    if session.get('role') != 'admin':
        return jsonify({'success': False, 'msg': '权限不足'})
    conn = sqlite3.connect('charger.db')
    cursor = conn.cursor()
    cursor.execute('SELECT id, username, role, reservation_allowed, violation_count FROM users')
    users = cursor.fetchall()
    conn.close()
    result = []
    for u in users:
        result.append({
            'id': u[0],
            'username': u[1],
            'role': u[2],
            'reservation_allowed': u[3] == 1,
            'violation_count': u[4]
        })
    return jsonify(result)

@app.route('/api/admin_reset_violations', methods=['POST'])
def admin_reset_violations():
    if session.get('role') != 'admin':
        return jsonify({'success': False, 'msg': '权限不足'})
    data = request.get_json()
    username = data.get('username')
    conn = sqlite3.connect('charger.db')
    cursor = conn.cursor()
    cursor.execute('''
        UPDATE users 
        SET violation_count = 0, reservation_allowed = 1
        WHERE username = ?
    ''', (username,))
    conn.commit()
    conn.close()
    return jsonify({'success': True, 'msg': f'用户 {username} 的违约记录已重置'})

if __name__ == '__main__':
    import os
    import sys
    
    # 初始化数据库
    init_db()
    
    # 启动预约超时检查线程
    start_reservation_checker()
    
    print('='*50)
    print('🚀 充电桩管理系统启动！')
    print('='*50)
    print('👤 用户登录: user / user123')
    print('👑 管理员登录: admin / admin123')
    print('='*50)
    print('✅ 数据库已初始化')
    print('='*50)
    
    # Railway 使用环境变量 PORT
    port = int(os.environ.get('PORT', 5000))
    app.run(host='0.0.0.0', port=port, debug=False)