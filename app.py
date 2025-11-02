"""
Project Elasia - 마인크래프트 서버 사전등록 시스템
Flask 기반 백엔드 서버
"""

from flask import Flask, render_template, request, jsonify, send_from_directory, redirect, url_for, session
from functools import wraps
import jwt
import json
import os
from datetime import datetime, timedelta
from werkzeug.utils import secure_filename
import uuid
import asyncio
import threading
import signal
import sys
import requests
from urllib.parse import urlencode
import socket
import struct
import logging

# 로깅 설정
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler('elasia_server.log', encoding='utf-8')
    ]
)

app = Flask(__name__)
app.config['SECRET_KEY'] = 'elasia-secret-key-2025'
app.config['UPLOAD_FOLDER'] = 'uploads'
app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024  # 16MB max file size
app.config['SESSION_TYPE'] = 'filesystem'

# 디스코드 OAuth2 설정
DISCORD_CLIENT_ID = None
DISCORD_CLIENT_SECRET = None
DISCORD_REDIRECT_URI = 'http://localhost:5000/discord/callback'
DISCORD_API_ENDPOINT = 'https://discord.com/api/v10'
DISCORD_OAUTH_URL = 'https://discord.com/api/oauth2/authorize'
DISCORD_TOKEN_URL = 'https://discord.com/api/oauth2/token'

# 업로드 폴더 생성
os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)

# 디스코드 봇 관련 변수
bot_thread = None
bot_loop = None
bot_running = False

# JSON 데이터 파일 경로
DATA_DIR = 'data'
os.makedirs(DATA_DIR, exist_ok=True)

USERS_FILE = os.path.join(DATA_DIR, 'users.json')
PLAYER_APPLICATIONS_FILE = os.path.join(DATA_DIR, 'player_applications.json')
GUIDE_APPLICATIONS_FILE = os.path.join(DATA_DIR, 'guide_applications.json')
ADMIN_FILE = os.path.join(DATA_DIR, 'admin.json')
NOTICES_FILE = os.path.join(DATA_DIR, 'notices.json')
SETTINGS_FILE = os.path.join(DATA_DIR, 'settings.json')
EVENTS_FILE = os.path.join(DATA_DIR, 'events.json')
INQUIRIES_FILE = os.path.join(DATA_DIR, 'inquiries.json')
ITEMS_FILE = os.path.join(DATA_DIR, 'items.json')
SHOP_FILE = os.path.join(DATA_DIR, 'shop.json')

# 데이터 초기화
def init_data_files():
    """JSON 데이터 파일 초기화"""
    if not os.path.exists(USERS_FILE):
        save_json(USERS_FILE, [])
    
    if not os.path.exists(PLAYER_APPLICATIONS_FILE):
        save_json(PLAYER_APPLICATIONS_FILE, [])
    
    if not os.path.exists(GUIDE_APPLICATIONS_FILE):
        save_json(GUIDE_APPLICATIONS_FILE, [])
    
    if not os.path.exists(ADMIN_FILE):
        save_json(ADMIN_FILE, [
            {
                'id': 'admin',
                'password': '150100',
                'name': '관리자'
            }
        ])
    
    if not os.path.exists(NOTICES_FILE):
        save_json(NOTICES_FILE, [])
    
    if not os.path.exists(SETTINGS_FILE):
        save_json(SETTINGS_FILE, {
            'player_recruitment_open': False,
            'guide_recruitment_open': False,
            'player_start_date': None,
            'player_end_date': None,
            'guide_start_date': None,
            'guide_end_date': None,
            'allowed_command_prefixes': ['give', 'roll', 'tp', 'summon', 'effect', 'enchant', 'origin'],
            'discord': {
                'bot_token': '',
                'guild_id': '',
                'developer_role_id': '',
                'guide_role_id': '',
                'player_role_id': '',
                'unverified_role_id': ''
            },
            'rcon': {
                'enabled': False,
                'host': 'localhost',
                'port': 25575,
                'password': ''
            }
        })
    
    if not os.path.exists(EVENTS_FILE):
        save_json(EVENTS_FILE, [])
    
    if not os.path.exists(INQUIRIES_FILE):
        save_json(INQUIRIES_FILE, [])
    
    if not os.path.exists(ITEMS_FILE):
        save_json(ITEMS_FILE, [])
    
    if not os.path.exists(SHOP_FILE):
        save_json(SHOP_FILE, [])

def load_json(filepath):
    """JSON 파일 로드"""
    try:
        with open(filepath, 'r', encoding='utf-8') as f:
            return json.load(f)
    except:
        return [] if filepath != SETTINGS_FILE else {}

def save_json(filepath, data):
    """JSON 파일 저장"""
    with open(filepath, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

# ==================== RCON 유틸리티 함수 ====================

class SimpleRCON:
    """간단한 RCON 클라이언트 (signal 이슈 없음)"""
    
    SERVERDATA_AUTH = 3
    SERVERDATA_AUTH_RESPONSE = 2
    SERVERDATA_EXECCOMMAND = 2
    SERVERDATA_RESPONSE_VALUE = 0
    
    def __init__(self, host, password, port=25575, timeout=10):
        self.host = host
        self.port = port
        self.password = password
        self.timeout = timeout
        self.sock = None
        
    def __enter__(self):
        self.connect()
        return self
        
    def __exit__(self, *args):
        self.disconnect()
        
    def connect(self):
        """RCON 서버에 연결"""
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.settimeout(self.timeout)
        self.sock.connect((self.host, self.port))
        
        # 인증
        self._send(self.SERVERDATA_AUTH, self.password)
        response = self._receive()
        
        if response[0] == -1:
            raise Exception("RCON 인증 실패: 잘못된 비밀번호")
            
    def disconnect(self):
        """연결 종료"""
        if self.sock:
            self.sock.close()
            self.sock = None
            
    def command(self, cmd):
        """명령어 실행"""
        self._send(self.SERVERDATA_EXECCOMMAND, cmd)
        response = self._receive()
        return response[1]
        
    def _send(self, cmd_type, message):
        """패킷 전송"""
        data = message.encode('utf-8')
        length = len(data) + 10
        packet = struct.pack('<iii', length, 0, cmd_type) + data + b'\x00\x00'
        self.sock.sendall(packet)
        
    def _receive(self):
        """패킷 수신"""
        length = struct.unpack('<i', self.sock.recv(4))[0]
        packet = self.sock.recv(length)
        request_id = struct.unpack('<i', packet[:4])[0]
        cmd_type = struct.unpack('<i', packet[4:8])[0]
        message = packet[8:-2].decode('utf-8')
        return (request_id, message)

def get_rcon_settings():
    """RCON 설정 가져오기"""
    settings = load_json(SETTINGS_FILE)
    return settings.get('rcon', {
        'enabled': False,
        'host': 'localhost',
        'port': 25575,
        'password': ''
    })

def send_rcon_command(command):
    """
    마인크래프트 서버에 RCON 명령어 전송
    
    Args:
        command (str): 실행할 마인크래프트 명령어
    
    Returns:
        tuple: (성공 여부, 응답 메시지)
    """
    rcon_settings = get_rcon_settings()
    
    # RCON이 비활성화되어 있으면 무시
    if not rcon_settings.get('enabled', False):
        logging.info(f"RCON이 비활성화되어 있어 명령어를 실행하지 않습니다: {command}")
        return (True, "RCON 비활성화됨")
    
    # 필수 설정 확인
    if not rcon_settings.get('password'):
        logging.error("RCON 비밀번호가 설정되지 않았습니다")
        return (False, "RCON 비밀번호가 설정되지 않았습니다")
    
    try:
        host = rcon_settings.get('host', 'localhost')
        port = int(rcon_settings.get('port', 25575))
        password = rcon_settings.get('password', '')
        
        # RCON 연결 및 명령어 실행
        with SimpleRCON(host, password, port) as rcon:
            response = rcon.command(command)
            logging.info(f"RCON 명령어 실행 성공: {command} -> {response}")
            return (True, response)
            
    except ConnectionRefusedError:
        error_msg = f"RCON 서버 연결 실패 ({host}:{port}) - 서버가 실행 중인지 확인하세요"
        logging.error(error_msg)
        return (False, error_msg)
    except Exception as e:
        error_msg = f"RCON 명령어 실행 오류: {str(e)}"
        logging.error(error_msg)
        return (False, error_msg)

def add_to_whitelist(minecraft_id):
    """
    플레이어를 화이트리스트에 추가
    
    Args:
        minecraft_id (str): 마인크래프트 닉네임
    
    Returns:
        tuple: (성공 여부, 메시지)
    """
    if not minecraft_id:
        return (False, "마인크래프트 닉네임이 없습니다")
    
    success, message = send_rcon_command(f"whitelist add {minecraft_id}")
    
    if success:
        logging.info(f"화이트리스트 추가 성공: {minecraft_id}")
        return (True, f"{minecraft_id}를 화이트리스트에 추가했습니다")
    else:
        logging.warning(f"화이트리스트 추가 실패: {minecraft_id} - {message}")
        return (False, f"화이트리스트 추가 실패: {message}")

def remove_from_whitelist(minecraft_id):
    """
    플레이어를 화이트리스트에서 제거
    
    Args:
        minecraft_id (str): 마인크래프트 닉네임
    
    Returns:
        tuple: (성공 여부, 메시지)
    """
    if not minecraft_id:
        return (False, "마인크래프트 닉네임이 없습니다")
    
    success, message = send_rcon_command(f"whitelist remove {minecraft_id}")
    
    if success:
        logging.info(f"화이트리스트 제거 성공: {minecraft_id}")
        return (True, f"{minecraft_id}를 화이트리스트에서 제거했습니다")
    else:
        logging.warning(f"화이트리스트 제거 실패: {minecraft_id} - {message}")
        return (False, f"화이트리스트 제거 실패: {message}")

def get_online_players():
    """
    현재 서버에 접속 중인 플레이어 목록 가져오기
    
    Returns:
        tuple: (성공 여부, 플레이어 목록 또는 오류 메시지)
    """
    import re
    
    success, message = send_rcon_command("list")
    
    if not success:
        return (False, [])
    
    try:
        # 디버깅: RCON 원본 응답 출력
        print(f"[DEBUG] RCON 'list' 명령어 원본 응답:")
        print(f"[DEBUG] {repr(message)}")
        print(f"[DEBUG] 줄 단위 분할:")
        for idx, line in enumerate(message.split('\n')):
            print(f"[DEBUG] Line {idx}: {repr(line)}")
        
        players = []
        
        # 마인크래프트 색상 코드 제거 함수 (§ 문자 + 한 글자)
        def remove_color_codes(text):
            return re.sub(r'§[0-9a-fk-or]', '', text)
        
        # 여러 줄로 된 응답 처리
        lines = message.split('\n')
        
        for line in lines:
            # 빈 줄이나 INFO 로그 제외
            if not line.strip() or '[INFO]' in line.upper():
                continue
            
            # Essentials 플러그인 형식: "§6default§r: §4Player1, Player2"
            if ':' in line and 'issued' not in line.lower():
                # 색상 코드 제거
                clean_line = remove_color_codes(line)
                print(f"[DEBUG] 색상 코드 제거 후: {repr(clean_line)}")
                
                # "default: EliasWhite" 또는 "world: Player1, Player2" 형식
                parts = clean_line.split(':', 1)
                if len(parts) > 1:
                    player_names = parts[1].strip()
                    if player_names:
                        # 쉼표로 구분된 플레이어 이름 추출
                        for player in player_names.split(','):
                            player = player.strip()
                            if player and player not in players:
                                players.append(player)
                                print(f"[DEBUG] 플레이어 추가 (Essentials 형식): {player}")
            
            # 바닐라 형식: "There are 3 of a max of 20 players online: Player1, Player2, Player3"
            elif "online:" in line.lower():
                clean_line = remove_color_codes(line)
                parts = clean_line.split("online:", 1)[1] if "online:" in clean_line.lower() else ""
                if parts:
                    players_str = parts.strip()
                    if players_str:
                        # 쉼표로 구분된 플레이어 이름 추출
                        for player in players_str.split(','):
                            player = player.strip()
                            if player and player not in players:
                                players.append(player)
                                print(f"[DEBUG] 플레이어 추가 (바닐라 형식): {player}")
        
        print(f"[DEBUG] 최종 플레이어 목록: {players}")
        
        if players:
            logging.info(f"온라인 플레이어 목록: {players}")
            return (True, players)
        else:
            # 플레이어가 없는 경우
            logging.info("현재 접속 중인 플레이어가 없습니다")
            return (True, [])
        
    except Exception as e:
        logging.error(f"플레이어 목록 파싱 오류: {str(e)}")
        return (False, [])

def is_player_online(minecraft_id):
    """
    특정 플레이어가 온라인인지 확인
    
    Args:
        minecraft_id (str): 마인크래프트 닉네임
    
    Returns:
        bool: 온라인 여부
    """
    success, players = get_online_players()
    
    if not success:
        return False
    
    return minecraft_id in players

# ==================== EssentialsX 경제 시스템 함수 ====================

def get_player_balance(minecraft_id):
    """
    플레이어의 잔액 조회 (EssentialsX)
    
    Args:
        minecraft_id (str): 마인크래프트 닉네임
    
    Returns:
        tuple: (성공 여부, 잔액 또는 오류 메시지)
    """
    if not minecraft_id:
        return (False, 0, "마인크래프트 닉네임이 없습니다")
    
    import re
    
    # EssentialsX balance 명령어 실행
    success, message = send_rcon_command(f"balance {minecraft_id}")
    
    if not success:
        logging.error(f"잔액 조회 실패: {minecraft_id} - {message}")
        return (False, 0, message)
    
    try:
        # 색상 코드 제거
        clean_message = re.sub(r'§[0-9a-fk-or]', '', message)
        
        # 디버깅: 원본 메시지 로그
        logging.info(f"[잔액 조회] 원본 메시지: {repr(message)}")
        logging.info(f"[잔액 조회] 정리된 메시지: {repr(clean_message)}")
        
        # 잔액 파싱
        # 예상 형식: "Balance of l3_3: $2,000,000" 또는 "Balance of bluetree11: $11,000"
        # 핵심: $ 기호를 먼저 찾고, 그 뒤의 숫자만 추출 (닉네임의 숫자는 무시)
        
        # $ 기호의 위치를 찾고, 그 이후 첫 번째 숫자 그룹을 추출
        dollar_pos = clean_message.find('$')
        if dollar_pos != -1:
            # $ 이후의 문자열에서 숫자 추출
            after_dollar = clean_message[dollar_pos + 1:]
            number_match = re.match(r'\s*([\d,]+(?:\.\d+)?)', after_dollar)
            if number_match:
                balance_str = number_match.group(1).replace(',', '')
                try:
                    balance = float(balance_str)
                    logging.info(f"[잔액 조회] 성공: {minecraft_id} - $ 이후 추출: '{number_match.group(1)}' → 최종 잔액: {balance}")
                    return (True, balance, "")
                except Exception as e:
                    logging.warning(f"[잔액 조회] 숫자 변환 실패: '{balance_str}' - {e}")
        
        # $ 기호가 없는 경우: "Balance:" 또는 "잔액:" 뒤에서 가장 큰 숫자 찾기
        balance_match = re.search(r'(?:balance|잔액)\s*:', clean_message, re.IGNORECASE)
        if balance_match:
            # "Balance:" 이후의 문자열에서 모든 숫자 추출
            after_balance = clean_message[balance_match.end():]
            all_numbers = re.findall(r'[\d,]+(?:\.\d+)?', after_balance)
            if all_numbers:
                # 가장 큰 숫자를 잔액으로 간주
                candidates = []
                for num_str in all_numbers:
                    try:
                        candidates.append(float(num_str.replace(',', '')))
                    except:
                        continue
                if candidates:
                    balance = max(candidates)
                    logging.info(f"[잔액 조회] 대체 파싱 성공 ($ 없음): {minecraft_id} - 선택된 잔액: {balance}")
                    return (True, balance, "")

        # 마지막 수단: 모든 숫자를 찾아 가장 큰 값 선택
        all_nums = re.findall(r'[\d,]+(?:\.\d+)?', clean_message)
        logging.info(f"[잔액 조회] 발견된 모든 숫자 토큰들: {all_nums}")

        candidates = []
        for tok in all_nums:
            try:
                num = float(tok.replace(',', ''))
                candidates.append(num)
            except:
                continue

        if candidates:
            balance = max(candidates)
            logging.info(f"[잔액 조회] 최종 대체 파싱: {minecraft_id} - 선택된 잔액 (최대값): {balance}")
            return (True, balance, "")

        logging.warning(f"[잔액 조회] 파싱 완전 실패: {minecraft_id} - {clean_message}")
        return (False, 0, "잔액을 확인할 수 없습니다")
            
    except Exception as e:
        error_msg = f"잔액 조회 오류: {str(e)}"
        logging.error(error_msg)
        return (False, 0, error_msg)

def take_player_money(minecraft_id, amount):
    """
    플레이어의 돈 차감 (EssentialsX)
    
    Args:
        minecraft_id (str): 마인크래프트 닉네임
        amount (float): 차감할 금액
    
    Returns:
        tuple: (성공 여부, 메시지)
    """
    if not minecraft_id:
        return (False, "마인크래프트 닉네임이 없습니다")
    
    if amount <= 0:
        return (False, "금액은 0보다 커야 합니다")
    
    # EssentialsX eco take 명령어 실행
    success, message = send_rcon_command(f"eco take {minecraft_id} {amount}")
    
    if success:
        logging.info(f"돈 차감 성공: {minecraft_id} - {amount}")
        return (True, f"{minecraft_id}님의 계정에서 {amount}원을 차감했습니다")
    else:
        logging.warning(f"돈 차감 실패: {minecraft_id} - {message}")
        return (False, f"돈 차감 실패: {message}")

def give_player_money(minecraft_id, amount):
    """
    플레이어에게 돈 지급 (EssentialsX)
    
    Args:
        minecraft_id (str): 마인크래프트 닉네임
        amount (float): 지급할 금액
    
    Returns:
        tuple: (성공 여부, 메시지)
    """
    if not minecraft_id:
        return (False, "마인크래프트 닉네임이 없습니다")
    
    if amount <= 0:
        return (False, "금액은 0보다 커야 합니다")
    
    # EssentialsX eco give 명령어 실행
    success, message = send_rcon_command(f"eco give {minecraft_id} {amount}")
    
    if success:
        logging.info(f"돈 지급 성공: {minecraft_id} - {amount}")
        return (True, f"{minecraft_id}님에게 {amount}원을 지급했습니다")
    else:
        logging.warning(f"돈 지급 실패: {minecraft_id} - {message}")
        return (False, f"돈 지급 실패: {message}")

def execute_item_command(minecraft_id, command):
    """
    아이템 지급 명령어 실행
    명령어 내의 @사용자를 실제 마인크래프트 ID로 치환
    
    Args:
        minecraft_id (str): 마인크래프트 닉네임
        command (str): 실행할 명령어 (예: "give @사용자 diamond 10")
    
    Returns:
        tuple: (성공 여부, 메시지)
    """
    if not minecraft_id:
        return (False, "마인크래프트 닉네임이 없습니다")
    
    if not command:
        return (False, "명령어가 없습니다")
    
    # @사용자를 실제 마인크래프트 ID로 치환
    final_command = command.replace('@사용자', minecraft_id).replace('@user', minecraft_id)
    
    # 명령어 실행
    success, message = send_rcon_command(final_command)
    
    if success:
        logging.info(f"아이템 지급 명령어 실행 성공: {minecraft_id} - {final_command}")
        return (True, f"아이템 지급 완료")
    else:
        logging.warning(f"아이템 지급 명령어 실행 실패: {minecraft_id} - {message}")
        return (False, f"아이템 지급 실패: {message}")

def get_minecraft_id_from_contact(contact):
    """
    연락처로 마인크래프트 ID 조회
    
    Args:
        contact (str): 사용자 연락처
    
    Returns:
        str: 마인크래프트 닉네임 (없으면 None)
    """
    # 플레이어 신청서에서 조회
    player_apps = load_json(PLAYER_APPLICATIONS_FILE)
    for app in player_apps:
        if app.get('contact') == contact:
            return app.get('minecraft_id')
    
    # 가이드 신청서에서 조회
    guide_apps = load_json(GUIDE_APPLICATIONS_FILE)
    for app in guide_apps:
        if app.get('contact') == contact:
            return app.get('minecraft_id')
    
    return None
    
    success, message = send_rcon_command(f"whitelist remove {minecraft_id}")
    
    if success:
        logging.info(f"화이트리스트 제거 성공: {minecraft_id}")
        return (True, f"{minecraft_id}를 화이트리스트에서 제거했습니다")
    else:
        logging.warning(f"화이트리스트 제거 실패: {minecraft_id} - {message}")
        return (False, f"화이트리스트 제거 실패: {message}")

# ==================== JWT 관련 함수 ====================

# JWT 토큰 생성
def create_token(user_id, user_type='user'):
    """JWT 토큰 생성"""
    payload = {
        'user_id': user_id,
        'user_type': user_type,
        'exp': datetime.utcnow() + timedelta(days=7)
    }
    return jwt.encode(payload, app.config['SECRET_KEY'], algorithm='HS256')

# JWT 토큰 검증 데코레이터
def token_required(f):
    """JWT 토큰 검증 데코레이터"""
    @wraps(f)
    def decorated(*args, **kwargs):
        token = request.headers.get('Authorization')
        
        if not token:
            return jsonify({'success': False, 'message': '토큰이 없습니다', 'logout': True}), 401
        
        try:
            if token.startswith('Bearer '):
                token = token[7:]
            
            data = jwt.decode(token, app.config['SECRET_KEY'], algorithms=['HS256'])
            
            # 사용자 타입이 admin이 아닌 경우 신청서 존재 여부 확인
            if data.get('user_type') != 'admin':
                user_contact = data.get('user_id')  # contact를 user_id로 저장했음
                
                # 플레이어 신청서 확인
                player_apps = load_json(PLAYER_APPLICATIONS_FILE)
                player_exists = any(app.get('contact') == user_contact for app in player_apps)
                
                if not player_exists:
                    # 가이드 신청서 확인
                    guide_apps = load_json(GUIDE_APPLICATIONS_FILE)
                    guide_exists = any(app.get('contact') == user_contact for app in guide_apps)
                    
                    if not guide_exists:
                        # 신청서가 삭제됨 - 자동 로그아웃
                        return jsonify({
                            'success': False, 
                            'message': '신청서가 삭제되었습니다. 다시 로그인해주세요.',
                            'logout': True
                        }), 401
            
            request.user = data
        except jwt.ExpiredSignatureError:
            return jsonify({'success': False, 'message': '토큰이 만료되었습니다', 'logout': True}), 401
        except:
            return jsonify({'success': False, 'message': '유효하지 않은 토큰입니다', 'logout': True}), 401
        
        return f(*args, **kwargs)
    
    return decorated

# 관리자 권한 확인 데코레이터
def admin_required(f):
    """관리자 권한 확인 데코레이터"""
    @wraps(f)
    def decorated(*args, **kwargs):
        token = request.headers.get('Authorization')
        
        if not token:
            return jsonify({'success': False, 'message': '토큰이 없습니다'}), 401
        
        try:
            if token.startswith('Bearer '):
                token = token[7:]
            
            data = jwt.decode(token, app.config['SECRET_KEY'], algorithms=['HS256'])
            
            if data.get('user_type') != 'admin':
                return jsonify({'success': False, 'message': '관리자 권한이 필요합니다'}), 403
            
            request.user = data
        except:
            return jsonify({'success': False, 'message': '유효하지 않은 토큰입니다'}), 401
        
        return f(*args, **kwargs)
    
    return decorated

# 가이드 또는 관리자 권한 확인 데코레이터
def guide_or_admin_required(f):
    """승인된 가이드 또는 관리자 권한 확인 데코레이터"""
    @wraps(f)
    def decorated(*args, **kwargs):
        token = request.headers.get('Authorization')
        
        if not token:
            return jsonify({'success': False, 'message': '토큰이 없습니다'}), 401
        
        try:
            if token.startswith('Bearer '):
                token = token[7:]
            
            data = jwt.decode(token, app.config['SECRET_KEY'], algorithms=['HS256'])
            user_type = data.get('user_type')
            
            # 관리자는 항상 허용
            if user_type == 'admin':
                request.user = data
                return f(*args, **kwargs)
            
            # 승인된 가이드인지 확인
            if user_type == 'guide':
                request.user = data
                return f(*args, **kwargs)
            
            return jsonify({'success': False, 'message': '접근 권한이 없습니다'}), 403
            
        except:
            return jsonify({'success': False, 'message': '유효하지 않은 토큰입니다'}), 401
        
        return f(*args, **kwargs)
    
    return decorated

# ==================== 라우트 ====================

@app.route('/')
def index():
    """메인 페이지"""
    return render_template('index.html')

@app.route('/player-apply')
def player_apply():
    """플레이어 신청 페이지"""
    return render_template('player_apply.html')

@app.route('/guide-apply')
def guide_apply():
    """가이드 신청 페이지"""
    return render_template('guide_apply.html')

@app.route('/mypage')
def mypage():
    """마이페이지"""
    return render_template('mypage.html')

@app.route('/shop')
def shop_page():
    """상점 페이지"""
    return render_template('shop.html')

@app.route('/admin')
def admin_page():
    """관리자 페이지"""
    return render_template('admin.html')

@app.route('/calendar')
def calendar_page():
    """캘린더 페이지"""
    return render_template('calendar.html')

@app.route('/notices-page')
def notices_page():
    """공지사항 페이지"""
    return render_template('notices.html')

# ==================== API 엔드포인트 ====================

@app.route('/api/login', methods=['POST'])
def login():
    """로그인"""
    data = request.json
    user_id = data.get('user_id', '').strip()
    password = data.get('password', '').strip()
    
    # 관리자 로그인 확인
    admins = load_json(ADMIN_FILE)
    for admin in admins:
        if admin['id'] == user_id and admin['password'] == password:
            token = create_token(user_id, 'admin')
            return jsonify({
                'success': True,
                'token': token,
                'user_type': 'admin',
                'message': '관리자 로그인 성공'
            })
    
    # 일반 사용자 로그인 (연락처 또는 이메일)
    users = load_json(USERS_FILE)
    for user in users:
        # 연락처로 로그인 (- 없이)
        if user['contact'].replace('-', '') == user_id and user['birth_date'] == password:
            # 승인된 가이드인지 확인
            guide_apps = load_json(GUIDE_APPLICATIONS_FILE)
            for guide_app in guide_apps:
                if guide_app['contact'] == user['contact'] and guide_app['status'] == 'approved':
                    token = create_token(user['contact'], 'guide')
                    return jsonify({
                        'success': True,
                        'token': token,
                        'user_type': 'guide',
                        'user_data': user,
                        'message': '가이드 로그인 성공'
                    })
            
            # 일반 사용자로 로그인
            token = create_token(user['contact'], 'user')
            return jsonify({
                'success': True,
                'token': token,
                'user_type': 'user',
                'user_data': user,
                'message': '로그인 성공'
            })
        
        # 이메일로 로그인
        if user['email'] == user_id and user['birth_date'] == password:
            # 승인된 가이드인지 확인
            guide_apps = load_json(GUIDE_APPLICATIONS_FILE)
            for guide_app in guide_apps:
                if guide_app['contact'] == user['contact'] and guide_app['status'] == 'approved':
                    token = create_token(user['contact'], 'guide')
                    return jsonify({
                        'success': True,
                        'token': token,
                        'user_type': 'guide',
                        'user_data': user,
                        'message': '가이드 로그인 성공'
                    })
            
            # 일반 사용자로 로그인
            token = create_token(user['contact'], 'user')
            return jsonify({
                'success': True,
                'token': token,
                'user_type': 'user',
                'user_data': user,
                'message': '로그인 성공'
            })
    
    return jsonify({'success': False, 'message': '아이디 또는 비밀번호가 일치하지 않습니다'}), 401

@app.route('/api/player-apply', methods=['POST'])
def submit_player_application():
    """플레이어 신청서 제출"""
    try:
        nickname = request.form.get('nickname')
        school = request.form.get('school')
        birth_date = request.form.get('birth_date')
        contact = request.form.get('contact')
        email = request.form.get('email')
        minecraft_id = request.form.get('minecraft_id')
        id_card = request.files.get('id_card')
        
        # 필수 필드 검증
        if not all([nickname, school, birth_date, contact, email, minecraft_id, id_card]):
            return jsonify({'success': False, 'message': '모든 필드를 입력해주세요'}), 400
        
        # 파일 저장
        filename = f"{uuid.uuid4()}_{secure_filename(id_card.filename)}"
        id_card_path = os.path.join(app.config['UPLOAD_FOLDER'], filename)
        id_card.save(id_card_path)
        
        # 사용자 정보 저장 또는 업데이트
        users = load_json(USERS_FILE)
        user_exists = False
        user_id = contact  # 연락처를 user_id로 사용
        
        for user in users:
            if user.get('user_id') == user_id or user.get('contact') == contact:
                user_exists = True
                # 기존 사용자 정보 업데이트
                user['user_id'] = user_id
                user['contact'] = contact
                user['email'] = email
                user['birth_date'] = birth_date
                user['school'] = school
                break
        
        if not user_exists:
            users.append({
                'user_id': user_id,
                'contact': contact,
                'email': email,
                'birth_date': birth_date,
                'school': school
            })
        
        save_json(USERS_FILE, users)
        
        # 신청서 저장
        applications = load_json(PLAYER_APPLICATIONS_FILE)
        
        # 기존 신청서 확인 (연락처 기준)
        existing_app = None
        for app_data in applications:
            if app_data['contact'] == contact:
                existing_app = app_data
                break
        
        application = {
            'id': existing_app['id'] if existing_app else str(uuid.uuid4()),
            'type': 'player',
            'nickname': nickname,
            'school': school,
            'birth_date': birth_date,
            'contact': contact,
            'email': email,
            'minecraft_id': minecraft_id,
            'id_card_path': id_card_path,
            'status': 'pending',  # pending, approved, rejected
            'admin_comment': '',
            'discord_id': existing_app.get('discord_id', '') if existing_app else '',
            'discord_username': existing_app.get('discord_username', '') if existing_app else '',
            'submitted_at': datetime.now().isoformat(),
            'updated_at': datetime.now().isoformat(),
            'ip_address': request.remote_addr
        }
        
        if existing_app:
            # 승인된 신청서는 수정 불가
            if existing_app['status'] == 'approved':
                return jsonify({'success': False, 'message': '이미 승인된 신청서는 수정할 수 없습니다'}), 400
            
            # 기존 신청서 업데이트
            applications = [app_data if app_data['id'] != existing_app['id'] else application for app_data in applications]
        else:
            applications.append(application)
        
        save_json(PLAYER_APPLICATIONS_FILE, applications)
        
        # JWT 토큰 생성
        token = jwt.encode({
            'user_id': user_id,
            'contact': contact,
            'exp': datetime.utcnow() + timedelta(days=7)
        }, app.config['SECRET_KEY'], algorithm='HS256')
        
        return jsonify({
            'success': True,
            'message': '플레이어 신청이 완료되었습니다',
            'application_id': application['id'],
            'token': token,
            'auto_login': True
        })
    
    except Exception as e:
        return jsonify({'success': False, 'message': f'오류가 발생했습니다: {str(e)}'}), 500

@app.route('/api/guide-apply', methods=['POST'])
def submit_guide_application():
    """가이드 신청서 제출"""
    try:
        nickname = request.form.get('nickname')
        real_name = request.form.get('real_name')
        school = request.form.get('school')
        birth_date = request.form.get('birth_date')
        contact = request.form.get('contact')
        email = request.form.get('email')
        minecraft_id = request.form.get('minecraft_id')
        id_card = request.files.get('id_card')
        self_introduction = request.form.get('self_introduction')
        
        # 필수 필드 검증
        if not all([nickname, real_name, school, birth_date, contact, email, minecraft_id, id_card, self_introduction]):
            return jsonify({'success': False, 'message': '모든 필드를 입력해주세요'}), 400
        
        # 파일 저장
        filename = f"{uuid.uuid4()}_{secure_filename(id_card.filename)}"
        id_card_path = os.path.join(app.config['UPLOAD_FOLDER'], filename)
        id_card.save(id_card_path)
        
        # 사용자 정보 저장 또는 업데이트
        users = load_json(USERS_FILE)
        user_exists = False
        user_id = contact  # 연락처를 user_id로 사용
        
        for user in users:
            if user.get('user_id') == user_id or user.get('contact') == contact:
                user_exists = True
                # 기존 사용자 정보 업데이트
                user['user_id'] = user_id
                user['contact'] = contact
                user['email'] = email
                user['birth_date'] = birth_date
                user['school'] = school
                break
        
        if not user_exists:
            users.append({
                'user_id': user_id,
                'contact': contact,
                'email': email,
                'birth_date': birth_date,
                'school': school
            })
        
        save_json(USERS_FILE, users)
        
        # 신청서 저장
        applications = load_json(GUIDE_APPLICATIONS_FILE)
        
        # 기존 신청서 확인
        existing_app = None
        for app_data in applications:
            if app_data['contact'] == contact:
                existing_app = app_data
                break
        
        application = {
            'id': existing_app['id'] if existing_app else str(uuid.uuid4()),
            'type': 'guide',
            'nickname': nickname,
            'real_name': real_name,
            'school': school,
            'birth_date': birth_date,
            'contact': contact,
            'email': email,
            'minecraft_id': minecraft_id,
            'id_card_path': id_card_path,
            'self_introduction': self_introduction,
            'status': 'pending',
            'admin_comment': '',
            'discord_id': existing_app.get('discord_id', '') if existing_app else '',
            'discord_username': existing_app.get('discord_username', '') if existing_app else '',
            'submitted_at': datetime.now().isoformat(),
            'updated_at': datetime.now().isoformat(),
            'ip_address': request.remote_addr
        }
        
        if existing_app:
            if existing_app['status'] == 'approved':
                return jsonify({'success': False, 'message': '이미 승인된 신청서는 수정할 수 없습니다'}), 400
            
            applications = [app_data if app_data['id'] != existing_app['id'] else application for app_data in applications]
        else:
            applications.append(application)
        
        save_json(GUIDE_APPLICATIONS_FILE, applications)
        
        # JWT 토큰 생성
        token = jwt.encode({
            'user_id': user_id,
            'contact': contact,
            'exp': datetime.utcnow() + timedelta(days=7)
        }, app.config['SECRET_KEY'], algorithm='HS256')
        
        return jsonify({
            'success': True,
            'message': '가이드 신청이 완료되었습니다',
            'application_id': application['id'],
            'token': token,
            'auto_login': True
        })
    
    except Exception as e:
        return jsonify({'success': False, 'message': f'오류가 발생했습니다: {str(e)}'}), 500

@app.route('/api/my-application', methods=['GET'])
@token_required
def get_my_application():
    """내 신청서 조회"""
    user_id = request.user['user_id']
    
    # 플레이어 신청서 확인
    player_apps = load_json(PLAYER_APPLICATIONS_FILE)
    for app in player_apps:
        if app['contact'] == user_id or app['contact'].replace('-', '') == user_id:
            return jsonify({'success': True, 'application': app})
    
    # 가이드 신청서 확인
    guide_apps = load_json(GUIDE_APPLICATIONS_FILE)
    for app in guide_apps:
        if app['contact'] == user_id or app['contact'].replace('-', '') == user_id:
            return jsonify({'success': True, 'application': app})
    
    return jsonify({'success': False, 'message': '신청서가 없습니다'})

@app.route('/api/update-application', methods=['POST'])
@token_required
def update_application():
    """신청서 수정"""
    try:
        user_id = request.user['user_id']
        
        # 기존 신청서 찾기
        player_apps = load_json(PLAYER_APPLICATIONS_FILE)
        guide_apps = load_json(GUIDE_APPLICATIONS_FILE)
        
        existing_app = None
        app_type = None
        app_list = None
        
        for app in player_apps:
            if app['contact'] == user_id or app['contact'].replace('-', '') == user_id:
                existing_app = app
                app_type = 'player'
                app_list = player_apps
                break
        
        if not existing_app:
            for app in guide_apps:
                if app['contact'] == user_id or app['contact'].replace('-', '') == user_id:
                    existing_app = app
                    app_type = 'guide'
                    app_list = guide_apps
                    break
        
        if not existing_app:
            return jsonify({'success': False, 'message': '신청서를 찾을 수 없습니다'}), 404
        
        # 승인된 신청서는 수정 불가
        if existing_app['status'] == 'approved':
            return jsonify({'success': False, 'message': '승인된 신청서는 수정할 수 없습니다'}), 400
        
        # 수정할 데이터 가져오기
        nickname = request.form.get('nickname')
        school = request.form.get('school')
        minecraft_id = request.form.get('minecraft_id')
        
        # 플레이어 신청서 수정
        if app_type == 'player':
            existing_app['nickname'] = nickname
            existing_app['school'] = school
            existing_app['minecraft_id'] = minecraft_id
            
            # 파일이 업로드된 경우에만 업데이트
            id_card = request.files.get('id_card')
            if id_card:
                # 기존 파일 삭제
                if existing_app.get('id_card_path') and os.path.exists(existing_app['id_card_path']):
                    try:
                        os.remove(existing_app['id_card_path'])
                    except:
                        pass
                
                # 새 파일 저장
                filename = f"{uuid.uuid4()}_{secure_filename(id_card.filename)}"
                id_card_path = os.path.join(app.config['UPLOAD_FOLDER'], filename)
                id_card.save(id_card_path)
                existing_app['id_card_path'] = id_card_path
            
            existing_app['updated_at'] = datetime.now().isoformat()
            existing_app['ip_address'] = request.remote_addr
            existing_app['status'] = 'pending'  # 수정 시 다시 심사 중으로 변경
            existing_app['admin_comment'] = ''
            
            save_json(PLAYER_APPLICATIONS_FILE, app_list)
            
        # 가이드 신청서 수정
        elif app_type == 'guide':
            real_name = request.form.get('real_name')
            self_introduction = request.form.get('self_introduction')
            
            existing_app['nickname'] = nickname
            existing_app['real_name'] = real_name
            existing_app['school'] = school
            existing_app['minecraft_id'] = minecraft_id
            existing_app['self_introduction'] = self_introduction
            
            # 파일이 업로드된 경우에만 업데이트
            id_card = request.files.get('id_card')
            if id_card:
                # 기존 파일 삭제
                if existing_app.get('id_card_path') and os.path.exists(existing_app['id_card_path']):
                    try:
                        os.remove(existing_app['id_card_path'])
                    except:
                        pass
                
                # 새 파일 저장
                filename = f"{uuid.uuid4()}_{secure_filename(id_card.filename)}"
                id_card_path = os.path.join(app.config['UPLOAD_FOLDER'], filename)
                id_card.save(id_card_path)
                existing_app['id_card_path'] = id_card_path
            
            existing_app['updated_at'] = datetime.now().isoformat()
            existing_app['ip_address'] = request.remote_addr
            existing_app['status'] = 'pending'  # 수정 시 다시 심사 중으로 변경
            existing_app['admin_comment'] = ''
            
            save_json(GUIDE_APPLICATIONS_FILE, app_list)
        
        return jsonify({
            'success': True,
            'message': '신청서가 수정되었습니다',
            'application_id': existing_app['id']
        })
    
    except Exception as e:
        return jsonify({'success': False, 'message': f'오류가 발생했습니다: {str(e)}'}), 500

@app.route('/api/update-discord', methods=['POST'])
@token_required
def update_discord():
    """디스코드 ID 등록"""
    data = request.json
    discord_id = data.get('discord_id')
    user_id = request.user['user_id']
    
    if not discord_id:
        return jsonify({'success': False, 'message': '디스코드 ID를 입력해주세요'}), 400
    
    # 플레이어 신청서 확인
    player_apps = load_json(PLAYER_APPLICATIONS_FILE)
    updated = False
    for app in player_apps:
        if (app['contact'] == user_id or app['contact'].replace('-', '') == user_id) and app['status'] == 'approved':
            app['discord_id'] = discord_id
            updated = True
            break
    
    if updated:
        save_json(PLAYER_APPLICATIONS_FILE, player_apps)
        return jsonify({'success': True, 'message': '디스코드 ID가 등록되었습니다'})
    
    # 가이드 신청서 확인
    guide_apps = load_json(GUIDE_APPLICATIONS_FILE)
    for app in guide_apps:
        if (app['contact'] == user_id or app['contact'].replace('-', '') == user_id) and app['status'] == 'approved':
            app['discord_id'] = discord_id
            save_json(GUIDE_APPLICATIONS_FILE, guide_apps)
            return jsonify({'success': True, 'message': '디스코드 ID가 등록되었습니다'})
    
    return jsonify({'success': False, 'message': '승인된 신청서가 없습니다'}), 400

@app.route('/api/update-minecraft', methods=['POST'])
@token_required
def update_minecraft():
    """마인크래프트 ID 등록"""
    data = request.json
    minecraft_id = data.get('minecraft_id')
    user_id = request.user['user_id']
    
    if not minecraft_id:
        return jsonify({'success': False, 'message': '마인크래프트 ID를 입력해주세요'}), 400
    
    # 플레이어 신청서 확인
    player_apps = load_json(PLAYER_APPLICATIONS_FILE)
    updated = False
    for app in player_apps:
        if app['contact'] == user_id or app['contact'].replace('-', '') == user_id:
            app['minecraft_id'] = minecraft_id
            updated = True
            break
    
    if updated:
        save_json(PLAYER_APPLICATIONS_FILE, player_apps)
        return jsonify({'success': True, 'message': '마인크래프트 ID가 등록되었습니다'})
    
    # 가이드 신청서 확인
    guide_apps = load_json(GUIDE_APPLICATIONS_FILE)
    for app in guide_apps:
        if app['contact'] == user_id or app['contact'].replace('-', '') == user_id:
            app['minecraft_id'] = minecraft_id
            save_json(GUIDE_APPLICATIONS_FILE, guide_apps)
            return jsonify({'success': True, 'message': '마인크래프트 ID가 등록되었습니다'})
    
    return jsonify({'success': False, 'message': '신청서가 없습니다'}), 400

@app.route('/api/cancel-application', methods=['POST'])
@token_required
def cancel_application():
    """신청 취소 (사용자 정보 및 업로드 파일 삭제)"""
    user_id = request.user['user_id']
    
    # 플레이어 신청서 확인
    player_apps = load_json(PLAYER_APPLICATIONS_FILE)
    for i, app in enumerate(player_apps):
        if app['contact'] == user_id or app['contact'].replace('-', '') == user_id:
            if app['status'] == 'approved':
                return jsonify({'success': False, 'message': '승인된 신청서는 취소할 수 없습니다'}), 400
            
            # 업로드된 스킨 파일 삭제
            if 'skin_file' in app and app['skin_file']:
                try:
                    if app['skin_file'].startswith('/static/'):
                        full_path = os.path.join(os.path.dirname(__file__), app['skin_file'].lstrip('/'))
                    else:
                        full_path = app['skin_file']
                    
                    if os.path.exists(full_path):
                        os.remove(full_path)
                        print(f"스킨 파일 삭제됨: {full_path}")
                except Exception as e:
                    print(f"파일 삭제 실패: {str(e)}")
            
            player_apps.pop(i)
            save_json(PLAYER_APPLICATIONS_FILE, player_apps)
            
            # 사용자 정보 삭제
            users = load_json(USERS_FILE)
            users = [user for user in users if user.get('user_id') != user_id]
            save_json(USERS_FILE, users)
            print(f"사용자 정보 삭제됨: {user_id}")
            
            return jsonify({'success': True, 'message': '신청이 취소되었습니다', 'logout': True})
    
    # 가이드 신청서 확인
    guide_apps = load_json(GUIDE_APPLICATIONS_FILE)
    for i, app in enumerate(guide_apps):
        if app['contact'] == user_id or app['contact'].replace('-', '') == user_id:
            if app['status'] == 'approved':
                return jsonify({'success': False, 'message': '승인된 신청서는 취소할 수 없습니다'}), 400
            
            # 업로드된 파일들 삭제
            files_to_delete = []
            if 'intro_image' in app and app['intro_image']:
                files_to_delete.append(app['intro_image'])
            if 'build_images' in app and app['build_images']:
                files_to_delete.extend(app['build_images'])
            
            for file_path_str in files_to_delete:
                try:
                    if file_path_str.startswith('/static/'):
                        full_path = os.path.join(os.path.dirname(__file__), file_path_str.lstrip('/'))
                    else:
                        full_path = file_path_str
                    
                    if os.path.exists(full_path):
                        os.remove(full_path)
                        print(f"파일 삭제됨: {full_path}")
                except Exception as e:
                    print(f"파일 삭제 실패: {str(e)}")
            
            guide_apps.pop(i)
            save_json(GUIDE_APPLICATIONS_FILE, guide_apps)
            
            # 사용자 정보 삭제
            users = load_json(USERS_FILE)
            users = [user for user in users if user.get('user_id') != user_id]
            save_json(USERS_FILE, users)
            print(f"사용자 정보 삭제됨: {user_id}")
            
            return jsonify({'success': True, 'message': '신청이 취소되었습니다', 'logout': True})
    
    return jsonify({'success': False, 'message': '신청서가 없습니다'}), 400

# ==================== 관리자 API ====================

@app.route('/api/admin/applications', methods=['GET'])
@admin_required
def get_all_applications():
    """모든 신청서 조회"""
    player_apps = load_json(PLAYER_APPLICATIONS_FILE)
    guide_apps = load_json(GUIDE_APPLICATIONS_FILE)
    
    return jsonify({
        'success': True,
        'player_applications': player_apps,
        'guide_applications': guide_apps
    })

@app.route('/api/admin/approve', methods=['POST'])
@admin_required
def approve_application():
    """신청서 승인"""
    data = request.json
    app_id = data.get('application_id')
    app_type = data.get('application_type')
    comment = data.get('comment', '')
    
    minecraft_id = None
    rcon_success = True
    rcon_message = ""
    
    if app_type == 'player':
        apps = load_json(PLAYER_APPLICATIONS_FILE)
        for app in apps:
            if app['id'] == app_id:
                # 이전 상태 확인
                previous_status = app.get('status', 'pending')
                
                # 신청서 승인 처리
                app['status'] = 'approved'
                app['admin_comment'] = comment
                app['approved_at'] = datetime.now().isoformat()
                
                # 마인크래프트 ID가 있으면 화이트리스트에 추가 (이전에 승인되지 않았던 경우에만)
                minecraft_id = app.get('minecraft_id')
                if minecraft_id and previous_status != 'approved':
                    rcon_success, rcon_message = add_to_whitelist(minecraft_id)
                
                save_json(PLAYER_APPLICATIONS_FILE, apps)
                
                # 응답 메시지 구성
                message = '신청서가 승인되었습니다'
                if minecraft_id:
                    if rcon_success:
                        message += f' (화이트리스트 추가 완료: {minecraft_id})'
                    else:
                        message += f' (경고: 화이트리스트 추가 실패 - {rcon_message})'
                
                return jsonify({
                    'success': True, 
                    'message': message,
                    'rcon_success': rcon_success,
                    'rcon_message': rcon_message
                })
    
    elif app_type == 'guide':
        apps = load_json(GUIDE_APPLICATIONS_FILE)
        for app in apps:
            if app['id'] == app_id:
                # 이전 상태 확인
                previous_status = app.get('status', 'pending')
                
                # 신청서 승인 처리
                app['status'] = 'approved'
                app['admin_comment'] = comment
                app['approved_at'] = datetime.now().isoformat()
                
                # 마인크래프트 ID가 있으면 화이트리스트에 추가 (이전에 승인되지 않았던 경우에만)
                minecraft_id = app.get('minecraft_id')
                if minecraft_id and previous_status != 'approved':
                    rcon_success, rcon_message = add_to_whitelist(minecraft_id)
                
                save_json(GUIDE_APPLICATIONS_FILE, apps)
                
                # 응답 메시지 구성
                message = '신청서가 승인되었습니다'
                if minecraft_id:
                    if rcon_success:
                        message += f' (화이트리스트 추가 완료: {minecraft_id})'
                    else:
                        message += f' (경고: 화이트리스트 추가 실패 - {rcon_message})'
                
                return jsonify({
                    'success': True, 
                    'message': message,
                    'rcon_success': rcon_success,
                    'rcon_message': rcon_message
                })
    
    return jsonify({'success': False, 'message': '신청서를 찾을 수 없습니다'}), 404

@app.route('/api/admin/reject', methods=['POST'])
@admin_required
def reject_application():
    """신청서 반려"""
    data = request.json
    app_id = data.get('application_id')
    app_type = data.get('application_type')
    comment = data.get('comment', '')
    
    if not comment:
        return jsonify({'success': False, 'message': '반려 사유를 입력해주세요'}), 400
    
    minecraft_id = None
    rcon_success = True
    rcon_message = ""
    
    if app_type == 'player':
        apps = load_json(PLAYER_APPLICATIONS_FILE)
        for app in apps:
            if app['id'] == app_id:
                # 이전에 승인된 상태였는지 확인
                was_approved = app['status'] == 'approved'
                
                # 반려 처리
                app['status'] = 'rejected'
                app['admin_comment'] = comment
                app['rejected_at'] = datetime.now().isoformat()
                
                # 승인 상태였다면 화이트리스트에서 제거
                minecraft_id = app.get('minecraft_id')
                if minecraft_id and was_approved:
                    rcon_success, rcon_message = remove_from_whitelist(minecraft_id)
                
                save_json(PLAYER_APPLICATIONS_FILE, apps)
                
                # 응답 메시지 구성
                message = '신청서가 반려되었습니다'
                if minecraft_id and was_approved:
                    if rcon_success:
                        message += f' (화이트리스트 제거 완료: {minecraft_id})'
                    else:
                        message += f' (경고: 화이트리스트 제거 실패 - {rcon_message})'
                
                return jsonify({
                    'success': True, 
                    'message': message,
                    'rcon_success': rcon_success,
                    'rcon_message': rcon_message
                })
    
    elif app_type == 'guide':
        apps = load_json(GUIDE_APPLICATIONS_FILE)
        for app in apps:
            if app['id'] == app_id:
                # 이전에 승인된 상태였는지 확인
                was_approved = app['status'] == 'approved'
                
                # 반려 처리
                app['status'] = 'rejected'
                app['admin_comment'] = comment
                app['rejected_at'] = datetime.now().isoformat()
                
                # 승인 상태였다면 화이트리스트에서 제거
                minecraft_id = app.get('minecraft_id')
                if minecraft_id and was_approved:
                    rcon_success, rcon_message = remove_from_whitelist(minecraft_id)
                
                save_json(GUIDE_APPLICATIONS_FILE, apps)
                
                # 응답 메시지 구성
                message = '신청서가 반려되었습니다'
                if minecraft_id and was_approved:
                    if rcon_success:
                        message += f' (화이트리스트 제거 완료: {minecraft_id})'
                    else:
                        message += f' (경고: 화이트리스트 제거 실패 - {rcon_message})'
                
                return jsonify({
                    'success': True, 
                    'message': message,
                    'rcon_success': rcon_success,
                    'rcon_message': rcon_message
                })
    
    return jsonify({'success': False, 'message': '신청서를 찾을 수 없습니다'}), 404

@app.route('/api/admin/reset-status', methods=['POST'])
@admin_required
def reset_application_status():
    """신청서 승인/반려 취소 (대기 상태로 변경)"""
    data = request.json
    app_id = data.get('application_id')
    app_type = data.get('application_type')
    
    minecraft_id = None
    rcon_success = True
    rcon_message = ""
    
    if app_type == 'player':
        apps = load_json(PLAYER_APPLICATIONS_FILE)
        for app in apps:
            if app['id'] == app_id:
                if app['status'] == 'pending':
                    return jsonify({'success': False, 'message': '이미 대기 중인 신청서입니다'}), 400
                
                # 이전에 승인된 상태였는지 확인
                was_approved = app['status'] == 'approved'
                
                # 상태 변경
                app['status'] = 'pending'
                app['admin_comment'] = ''
                if 'approved_at' in app:
                    del app['approved_at']
                if 'rejected_at' in app:
                    del app['rejected_at']
                app['reset_at'] = datetime.now().isoformat()
                
                # 승인 취소인 경우 화이트리스트에서 제거
                minecraft_id = app.get('minecraft_id')
                if minecraft_id and was_approved:
                    rcon_success, rcon_message = remove_from_whitelist(minecraft_id)
                
                save_json(PLAYER_APPLICATIONS_FILE, apps)
                
                # 응답 메시지 구성
                message = '신청서가 대기 상태로 변경되었습니다'
                if minecraft_id and was_approved:
                    if rcon_success:
                        message += f' (화이트리스트 제거 완료: {minecraft_id})'
                    else:
                        message += f' (경고: 화이트리스트 제거 실패 - {rcon_message})'
                
                return jsonify({
                    'success': True, 
                    'message': message,
                    'rcon_success': rcon_success,
                    'rcon_message': rcon_message
                })
    
    elif app_type == 'guide':
        apps = load_json(GUIDE_APPLICATIONS_FILE)
        for app in apps:
            if app['id'] == app_id:
                if app['status'] == 'pending':
                    return jsonify({'success': False, 'message': '이미 대기 중인 신청서입니다'}), 400
                
                # 이전에 승인된 상태였는지 확인
                was_approved = app['status'] == 'approved'
                
                # 상태 변경
                app['status'] = 'pending'
                app['admin_comment'] = ''
                if 'approved_at' in app:
                    del app['approved_at']
                if 'rejected_at' in app:
                    del app['rejected_at']
                app['reset_at'] = datetime.now().isoformat()
                
                # 승인 취소인 경우 화이트리스트에서 제거
                minecraft_id = app.get('minecraft_id')
                if minecraft_id and was_approved:
                    rcon_success, rcon_message = remove_from_whitelist(minecraft_id)
                
                save_json(GUIDE_APPLICATIONS_FILE, apps)
                
                # 응답 메시지 구성
                message = '신청서가 대기 상태로 변경되었습니다'
                if minecraft_id and was_approved:
                    if rcon_success:
                        message += f' (화이트리스트 제거 완료: {minecraft_id})'
                    else:
                        message += f' (경고: 화이트리스트 제거 실패 - {rcon_message})'
                
                return jsonify({
                    'success': True, 
                    'message': message,
                    'rcon_success': rcon_success,
                    'rcon_message': rcon_message
                })
    
    return jsonify({'success': False, 'message': '신청서를 찾을 수 없습니다'}), 404

@app.route('/api/admin/update-application', methods=['POST'])
@admin_required
def admin_update_application():
    """관리자의 신청서 수정"""
    try:
        # 폼 데이터 받기
        app_id = request.form.get('application_id')
        app_type = request.form.get('application_type')
        
        if not app_id or not app_type:
            return jsonify({'success': False, 'message': '신청서 ID와 타입이 필요합니다'}), 400
        
        # 공통 필드
        nickname = request.form.get('nickname')
        school = request.form.get('school')
        birth_date = request.form.get('birth_date')
        contact = request.form.get('contact')
        email = request.form.get('email')
        minecraft_id = request.form.get('minecraft_id')
        
        # 파일 업로드 (선택사항)
        id_card = request.files.get('id_card')
        id_card_path = None
        
        if id_card and id_card.filename:
            filename = f"{uuid.uuid4()}_{secure_filename(id_card.filename)}"
            id_card_path = os.path.join(app.config['UPLOAD_FOLDER'], filename)
            id_card.save(id_card_path)
        
        # 신청 타입에 따라 처리
        if app_type == 'player':
            apps = load_json(PLAYER_APPLICATIONS_FILE)
            for i, app_data in enumerate(apps):
                if app_data['id'] == app_id:
                    # 기존 파일 경로 보존 (새 파일이 업로드되지 않은 경우)
                    if not id_card_path:
                        id_card_path = app_data.get('id_card_path')
                    
                    # 신청서 업데이트
                    apps[i]['nickname'] = nickname
                    apps[i]['school'] = school
                    apps[i]['birth_date'] = birth_date
                    apps[i]['contact'] = contact
                    apps[i]['email'] = email
                    apps[i]['minecraft_id'] = minecraft_id
                    if id_card_path:
                        apps[i]['id_card_path'] = id_card_path
                    apps[i]['updated_at'] = datetime.now().isoformat()
                    apps[i]['updated_by_admin'] = True
                    
                    save_json(PLAYER_APPLICATIONS_FILE, apps)
                    
                    return jsonify({
                        'success': True,
                        'message': '플레이어 신청서가 수정되었습니다'
                    })
            
            return jsonify({'success': False, 'message': '신청서를 찾을 수 없습니다'}), 404
        
        elif app_type == 'guide':
            real_name = request.form.get('real_name')
            self_introduction = request.form.get('self_introduction')
            
            apps = load_json(GUIDE_APPLICATIONS_FILE)
            for i, app_data in enumerate(apps):
                if app_data['id'] == app_id:
                    # 기존 파일 경로 보존
                    if not id_card_path:
                        id_card_path = app_data.get('id_card_path')
                    
                    # 신청서 업데이트
                    apps[i]['nickname'] = nickname
                    apps[i]['real_name'] = real_name
                    apps[i]['school'] = school
                    apps[i]['birth_date'] = birth_date
                    apps[i]['contact'] = contact
                    apps[i]['email'] = email
                    apps[i]['minecraft_id'] = minecraft_id
                    if id_card_path:
                        apps[i]['id_card_path'] = id_card_path
                    apps[i]['self_introduction'] = self_introduction
                    apps[i]['updated_at'] = datetime.now().isoformat()
                    apps[i]['updated_by_admin'] = True
                    
                    save_json(GUIDE_APPLICATIONS_FILE, apps)
                    
                    return jsonify({
                        'success': True,
                        'message': '가이드 신청서가 수정되었습니다'
                    })
            
            return jsonify({'success': False, 'message': '신청서를 찾을 수 없습니다'}), 404
        
        else:
            return jsonify({'success': False, 'message': '잘못된 신청 타입입니다'}), 400
    
    except Exception as e:
        logging.error(f"신청서 수정 오류: {str(e)}")
        return jsonify({'success': False, 'message': f'오류가 발생했습니다: {str(e)}'}), 500

@app.route('/api/admin/delete-application', methods=['POST'])
@admin_required
def delete_application():
    """신청서 삭제 (업로드된 파일도 함께 삭제)"""
    data = request.json
    app_type = data.get('type')
    app_id = data.get('applicationId') or data.get('userId')
    
    if not app_type or not app_id:
        return jsonify({'success': False, 'message': f'잘못된 요청입니다. type={app_type}, id={app_id}'}), 400
    
    # 파일 경로 설정
    if app_type == 'player':
        file_path = PLAYER_APPLICATIONS_FILE
    elif app_type == 'guide':
        file_path = GUIDE_APPLICATIONS_FILE
    else:
        return jsonify({'success': False, 'message': '잘못된 신청 유형입니다'}), 400
    
    applications = load_json(file_path)
    
    # 해당 신청서 찾기 (id, user_id, contact로 검색)
    application = None
    for app in applications:
        if app.get('id') == app_id or app.get('user_id') == app_id or app.get('contact') == app_id:
            application = app
            break
    
    if not application:
        return jsonify({'success': False, 'message': '신청서를 찾을 수 없습니다'}), 404
    
    # 실제 삭제에 사용할 식별자 저장
    app_contact = application.get('contact')  # contact가 실제 user_id
    app_unique_id = application.get('id')
    
    # 업로드된 파일 삭제
    files_to_delete = []
    
    if app_type == 'player':
        if 'skin_file' in application and application['skin_file']:
            files_to_delete.append(application['skin_file'])
    elif app_type == 'guide':
        if 'intro_image' in application and application['intro_image']:
            files_to_delete.append(application['intro_image'])
        if 'build_images' in application and application['build_images']:
            files_to_delete.extend(application['build_images'])
    
    # 실제 파일 삭제
    for file_path_str in files_to_delete:
        try:
            # 파일 경로가 상대 경로인 경우 절대 경로로 변환
            if file_path_str.startswith('/static/'):
                full_path = os.path.join(os.path.dirname(__file__), file_path_str.lstrip('/'))
            else:
                full_path = file_path_str
            
            if os.path.exists(full_path):
                os.remove(full_path)
                print(f"파일 삭제됨: {full_path}")
        except Exception as e:
            print(f"파일 삭제 실패: {file_path_str}, 오류: {str(e)}")
    
    # 신청서 삭제 (id, contact로 확인)
    applications = [app for app in applications if not (app.get('id') == app_unique_id or app.get('contact') == app_contact)]
    save_json(file_path, applications)
    
    # 사용자 정보도 함께 삭제 (contact가 user_id로 사용됨)
    users = load_json(USERS_FILE)
    users = [user for user in users if user.get('user_id') != app_contact and user.get('contact') != app_contact]
    save_json(USERS_FILE, users)
    print(f"사용자 정보 삭제됨: {app_contact}")
    
    return jsonify({'success': True, 'message': '신청서, 사용자 정보 및 관련 파일이 삭제되었습니다'})

@app.route('/api/admin/search', methods=['GET'])
@admin_required
def search_applications():
    """신청자 검색"""
    query = request.args.get('query', '').strip()
    
    if not query:
        return jsonify({'success': False, 'message': '검색어를 입력해주세요'}), 400
    
    player_apps = load_json(PLAYER_APPLICATIONS_FILE)
    guide_apps = load_json(GUIDE_APPLICATIONS_FILE)
    
    results = []
    
    for app in player_apps:
        if (query in app.get('contact', '') or 
            query in app.get('email', '') or 
            query in app.get('birth_date', '') or
            query in app.get('nickname', '')):
            results.append(app)
    
    for app in guide_apps:
        if (query in app.get('contact', '') or 
            query in app.get('email', '') or 
            query in app.get('birth_date', '') or
            query in app.get('nickname', '') or
            query in app.get('real_name', '')):
            results.append(app)
    
    return jsonify({'success': True, 'results': results})

@app.route('/api/admin/settings', methods=['GET', 'POST'])
@admin_required
def manage_settings():
    """모집 설정 관리"""
    if request.method == 'GET':
        settings = load_json(SETTINGS_FILE)
        return jsonify({'success': True, 'settings': settings})
    
    elif request.method == 'POST':
        data = request.json
        settings = load_json(SETTINGS_FILE)
        
        if 'player_recruitment_open' in data:
            settings['player_recruitment_open'] = data['player_recruitment_open']
        
        if 'guide_recruitment_open' in data:
            settings['guide_recruitment_open'] = data['guide_recruitment_open']
        
        if 'player_start_date' in data:
            settings['player_start_date'] = data['player_start_date']
        
        if 'player_end_date' in data:
            settings['player_end_date'] = data['player_end_date']
        
        if 'guide_start_date' in data:
            settings['guide_start_date'] = data['guide_start_date']
        
        if 'guide_end_date' in data:
            settings['guide_end_date'] = data['guide_end_date']
        
        # 허용 명령어 접두사 설정
        if 'allowed_command_prefixes' in data:
            settings['allowed_command_prefixes'] = data['allowed_command_prefixes']
        
        # 디스코드 설정 저장
        if 'discord' in data:
            if 'discord' not in settings:
                settings['discord'] = {}
            settings['discord'].update(data['discord'])
        
        # RCON 설정 저장
        if 'rcon' in data:
            if 'rcon' not in settings:
                settings['rcon'] = {}
            settings['rcon'].update(data['rcon'])
        
        save_json(SETTINGS_FILE, settings)
        return jsonify({'success': True, 'message': '설정이 저장되었습니다'})

@app.route('/api/admin/rcon/test', methods=['POST'])
@admin_required
def test_rcon_connection():
    """RCON 연결 테스트"""
    data = request.json
    
    # 테스트용 설정이 제공되면 사용, 아니면 저장된 설정 사용
    if data:
        test_host = data.get('host', 'localhost')
        test_port = int(data.get('port', 25575))
        test_password = data.get('password', '')
        
        if not test_password:
            return jsonify({'success': False, 'message': 'RCON 비밀번호를 입력해주세요'}), 400
        
        try:
            with SimpleRCON(test_host, test_password, test_port) as rcon:
                response = rcon.command("list")
                return jsonify({
                    'success': True, 
                    'message': 'RCON 연결 성공!',
                    'response': response
                })
        except ConnectionRefusedError:
            return jsonify({
                'success': False, 
                'message': f'RCON 서버 연결 실패 ({test_host}:{test_port}) - 서버가 실행 중인지 확인하세요'
            }), 400
        except Exception as e:
            return jsonify({
                'success': False, 
                'message': f'RCON 연결 오류: {str(e)}'
            }), 400
    else:
        # 저장된 설정으로 테스트
        rcon_settings = get_rcon_settings()
        
        if not rcon_settings.get('password'):
            return jsonify({'success': False, 'message': 'RCON 비밀번호가 설정되지 않았습니다'}), 400
        
        success, message = send_rcon_command("list")
        
        if success:
            return jsonify({
                'success': True, 
                'message': 'RCON 연결 성공!',
                'response': message
            })
        else:
            return jsonify({
                'success': False, 
                'message': message
            }), 400

@app.route('/api/settings', methods=['GET'])
def get_settings():
    """모집 설정 조회 (공개)"""
    settings = load_json(SETTINGS_FILE)
    return jsonify({'success': True, 'settings': settings})

# ==================== 아이템 관리 API ====================

@app.route('/api/admin/items', methods=['GET', 'POST'])
@guide_or_admin_required
def manage_items():
    """아이템 관리 (조회/등록)"""
    if request.method == 'GET':
        # 아이템 목록 조회
        items = load_json(ITEMS_FILE)
        return jsonify({'success': True, 'items': items})
    
    elif request.method == 'POST':
        # 아이템 등록
        data = request.json
        serial_number = data.get('serial_number', '').strip()
        item_name = data.get('item_name', '').strip()
        command = data.get('command', '').strip()
        
        if not serial_number or not item_name or not command:
            return jsonify({'success': False, 'message': '모든 필드를 입력해주세요'}), 400
        
        # 허용된 명령어 접두사 확인 (관리자가 아닌 경우에만 검증)
        user_type = request.user.get('user_type', 'user')
        if user_type != 'admin':
            settings = load_json(SETTINGS_FILE)
            allowed_prefixes = settings.get('allowed_command_prefixes', [])
            
            if allowed_prefixes:  # 허용 목록이 설정되어 있으면 검증
                command_prefix = command.split()[0] if command else ''
                if command_prefix not in allowed_prefixes:
                    return jsonify({
                        'success': False, 
                        'message': f'허용되지 않은 명령어입니다. 허용된 명령어: {", ".join(allowed_prefixes)}'
                    }), 403
        
        items = load_json(ITEMS_FILE)
        
        # 중복 일련번호 확인
        if any(item['serial_number'] == serial_number for item in items):
            return jsonify({'success': False, 'message': '이미 존재하는 일련번호입니다'}), 400
        
        # 새 아이템 생성
        new_item = {
            'id': str(uuid.uuid4()),
            'serial_number': serial_number,
            'item_name': item_name,
            'command': command,
            'is_used': False,
            'is_reserved': False,
            'reserved_by': None,
            'reserved_by_minecraft_id': None,
            'reserved_at': None,
            'created_at': datetime.now().isoformat(),
            'used_at': None,
            'used_by': None,
            'used_by_minecraft_id': None
        }
        
        items.append(new_item)
        save_json(ITEMS_FILE, items)
        
        logging.info(f"아이템 등록: {serial_number} - {item_name}")
        return jsonify({
            'success': True, 
            'message': '아이템이 등록되었습니다',
            'item': new_item
        })

@app.route('/api/admin/items/<item_id>', methods=['DELETE'])
@guide_or_admin_required
def delete_item(item_id):
    """아이템 삭제"""
    items = load_json(ITEMS_FILE)
    
    # 아이템 찾기
    item = next((item for item in items if item['id'] == item_id), None)
    
    if not item:
        return jsonify({'success': False, 'message': '아이템을 찾을 수 없습니다'}), 404
    
    # 아이템 제거
    items = [item for item in items if item['id'] != item_id]
    save_json(ITEMS_FILE, items)
    
    logging.info(f"아이템 삭제: {item['serial_number']} - {item['item_name']}")
    return jsonify({'success': True, 'message': '아이템이 삭제되었습니다'})

# ==================== 사용자 아이템 API ====================

@app.route('/api/items/verify', methods=['POST'])
@token_required
def verify_item():
    """일련번호 조회"""
    data = request.json
    serial_number = data.get('serial_number', '').strip()
    
    if not serial_number:
        return jsonify({'success': False, 'message': '일련번호를 입력해주세요'}), 400
    
    items = load_json(ITEMS_FILE)
    
    # 일련번호로 아이템 찾기
    item = next((item for item in items if item['serial_number'] == serial_number), None)
    
    if not item:
        return jsonify({
            'success': False, 
            'message': '일치하는 아이템이 없습니다. 가짜 일련번호입니다.',
            'is_fake': True
        })
    
    # 이미 사용된 아이템인지 확인
    if item['is_used']:
        return jsonify({
            'success': False,
            'message': f'이미 사용된 아이템입니다. (사용일: {item["used_at"][:10] if item["used_at"] else "알 수 없음"})',
            'is_used': True
        })
    
    # 보관된 아이템인지 확인
    if item.get('is_reserved', False):
        # 보관한 사용자 본인인지 확인
        user_contact = request.user.get('user_id')
        if item.get('reserved_by') == user_contact:
            # 본인이 보관한 아이템
            return jsonify({
                'success': True,
                'message': '본인이 보관 중인 아이템입니다',
                'is_reserved_by_me': True,
                'item': {
                    'id': item['id'],
                    'serial_number': item['serial_number'],
                    'item_name': item['item_name'],
                    'is_used': item['is_used'],
                    'is_reserved': item['is_reserved'],
                    'reserved_at': item.get('reserved_at')
                }
            })
        else:
            # 다른 사용자가 보관한 아이템
            return jsonify({
                'success': False,
                'message': '다른 사용자가 보관 중인 아이템입니다',
                'is_reserved': True
            })
    
    # 진짜 아이템
    return jsonify({
        'success': True,
        'message': '일치하는 아이템을 찾았습니다',
        'item': {
            'id': item['id'],
            'serial_number': item['serial_number'],
            'item_name': item['item_name'],
            'is_used': item['is_used'],
            'is_reserved': False
        }
    })

@app.route('/api/items/use', methods=['POST'])
@token_required
def use_item():
    """아이템 사용"""
    data = request.json
    item_id = data.get('item_id', '').strip()
    
    if not item_id:
        return jsonify({'success': False, 'message': '아이템 ID가 필요합니다'}), 400
    
    # 사용자 정보 가져오기
    user_contact = request.user.get('user_id')
    
    # 사용자의 마인크래프트 ID 찾기
    player_apps = load_json(PLAYER_APPLICATIONS_FILE)
    guide_apps = load_json(GUIDE_APPLICATIONS_FILE)
    
    minecraft_id = None
    
    # 플레이어 신청서에서 찾기
    for app in player_apps:
        if app.get('contact') == user_contact and app.get('status') == 'approved':
            minecraft_id = app.get('minecraft_id')
            break
    
    # 가이드 신청서에서 찾기
    if not minecraft_id:
        for app in guide_apps:
            if app.get('contact') == user_contact and app.get('status') == 'approved':
                minecraft_id = app.get('minecraft_id')
                break
    
    if not minecraft_id:
        return jsonify({
            'success': False, 
            'message': '승인된 신청서가 없습니다. 마인크래프트 ID를 찾을 수 없습니다.'
        }), 400
    
    # 플레이어가 온라인인지 확인
    if not is_player_online(minecraft_id):
        return jsonify({
            'success': False,
            'message': f'마인크래프트 서버에 접속되어 있지 않습니다. ({minecraft_id})\n아이템을 사용하려면 서버에 접속해주세요.'
        }), 400
    
    # 아이템 찾기
    items = load_json(ITEMS_FILE)
    item = next((item for item in items if item['id'] == item_id), None)
    
    if not item:
        return jsonify({'success': False, 'message': '아이템을 찾을 수 없습니다'}), 404
    
    # 이미 사용된 아이템인지 확인
    if item['is_used']:
        return jsonify({
            'success': False,
            'message': '이미 사용된 아이템입니다'
        }), 400
    
    # 명령어에서 @사용자를 실제 마인크래프트 ID로 치환
    command = item['command'].replace('@사용자', minecraft_id)
    
    # RCON으로 명령어 실행
    success, message = send_rcon_command(command)
    
    if not success:
        logging.error(f"아이템 사용 실패: {item['serial_number']} - {message}")
        return jsonify({
            'success': False,
            'message': f'아이템 사용 중 오류가 발생했습니다: {message}'
        }), 500
    
    # 아이템을 사용 완료 상태로 변경
    for i, itm in enumerate(items):
        if itm['id'] == item_id:
            items[i]['is_used'] = True
            items[i]['used_at'] = datetime.now().isoformat()
            items[i]['used_by'] = user_contact
            items[i]['used_by_minecraft_id'] = minecraft_id
            # 보관한 아이템이었다면 보관 상태 해제
            if items[i].get('is_reserved', False):
                items[i]['is_reserved'] = False
                items[i]['reserved_by'] = None
                items[i]['reserved_by_minecraft_id'] = None
                items[i]['reserved_at'] = None
                logging.info(f"보관 아이템 사용 완료: {item['serial_number']} - 보관함에서 제거됨")
            break
    
    save_json(ITEMS_FILE, items)
    
    logging.info(f"아이템 사용: {item['serial_number']} - {item['item_name']} by {minecraft_id}")
    
    return jsonify({
        'success': True,
        'message': f'아이템을 사용했습니다!\n명령어가 실행되었습니다: {command}',
        'rcon_response': message
    })

@app.route('/api/items/reserve', methods=['POST'])
@token_required
def reserve_item():
    """아이템 보관"""
    data = request.json
    item_id = data.get('item_id', '').strip()
    
    if not item_id:
        return jsonify({'success': False, 'message': '아이템 ID가 필요합니다'}), 400
    
    # 사용자 정보 가져오기
    user_contact = request.user.get('user_id')
    
    # 사용자의 마인크래프트 ID 찾기
    player_apps = load_json(PLAYER_APPLICATIONS_FILE)
    guide_apps = load_json(GUIDE_APPLICATIONS_FILE)
    
    minecraft_id = None
    
    # 플레이어 신청서에서 찾기
    for app in player_apps:
        if app.get('contact') == user_contact and app.get('status') == 'approved':
            minecraft_id = app.get('minecraft_id')
            break
    
    # 가이드 신청서에서 찾기
    if not minecraft_id:
        for app in guide_apps:
            if app.get('contact') == user_contact and app.get('status') == 'approved':
                minecraft_id = app.get('minecraft_id')
                break
    
    if not minecraft_id:
        return jsonify({
            'success': False, 
            'message': '승인된 신청서가 없습니다. 마인크래프트 ID를 찾을 수 없습니다.'
        }), 400
    
    # 아이템 찾기
    items = load_json(ITEMS_FILE)
    item = next((item for item in items if item['id'] == item_id), None)
    
    if not item:
        return jsonify({'success': False, 'message': '아이템을 찾을 수 없습니다'}), 404
    
    # 이미 사용된 아이템인지 확인
    if item['is_used']:
        return jsonify({
            'success': False,
            'message': '이미 사용된 아이템입니다'
        }), 400
    
    # 이미 보관된 아이템인지 확인
    if item.get('is_reserved', False):
        return jsonify({
            'success': False,
            'message': '이미 보관된 아이템입니다'
        }), 400
    
    # 아이템을 보관 상태로 변경
    for i, itm in enumerate(items):
        if itm['id'] == item_id:
            items[i]['is_reserved'] = True
            items[i]['reserved_at'] = datetime.now().isoformat()
            items[i]['reserved_by'] = user_contact
            items[i]['reserved_by_minecraft_id'] = minecraft_id
            break
    
    save_json(ITEMS_FILE, items)
    
    logging.info(f"아이템 보관: {item['serial_number']} - {item['item_name']} by {minecraft_id}")
    
    return jsonify({
        'success': True,
        'message': '아이템을 보관했습니다!\n마이페이지에서 보관한 아이템을 확인하고 사용할 수 있습니다.'
    })

@app.route('/api/items/unreserve', methods=['POST'])
@token_required
def unreserve_item():
    """아이템 보관 취소"""
    data = request.json
    item_id = data.get('item_id', '').strip()
    
    if not item_id:
        return jsonify({'success': False, 'message': '아이템 ID가 필요합니다'}), 400
    
    # 사용자 정보 가져오기
    user_contact = request.user.get('user_id')
    
    # 아이템 찾기
    items = load_json(ITEMS_FILE)
    item = next((item for item in items if item['id'] == item_id), None)
    
    if not item:
        return jsonify({'success': False, 'message': '아이템을 찾을 수 없습니다'}), 404
    
    # 보관한 사용자 본인인지 확인
    if item.get('reserved_by') != user_contact:
        return jsonify({
            'success': False,
            'message': '본인이 보관한 아이템만 취소할 수 있습니다'
        }), 403
    
    # 아이템 보관 취소
    for i, itm in enumerate(items):
        if itm['id'] == item_id:
            items[i]['is_reserved'] = False
            items[i]['reserved_at'] = None
            items[i]['reserved_by'] = None
            items[i]['reserved_by_minecraft_id'] = None
            break
    
    save_json(ITEMS_FILE, items)
    
    logging.info(f"아이템 보관 취소: {item['serial_number']} - {item['item_name']}")
    
    return jsonify({
        'success': True,
        'message': '아이템 보관이 취소되었습니다'
    })

@app.route('/api/items/my-reserved', methods=['GET'])
@token_required
def get_my_reserved_items():
    """내가 보관한 아이템 목록"""
    user_contact = request.user.get('user_id')
    
    items = load_json(ITEMS_FILE)
    my_reserved_items = [
        item for item in items 
        if item.get('is_reserved', False) and item.get('reserved_by') == user_contact
    ]
    
    return jsonify({
        'success': True,
        'items': my_reserved_items
    })

@app.route('/api/admin/notices', methods=['GET', 'POST'])
@guide_or_admin_required
def manage_notices():
    """공지사항 관리"""
    if request.method == 'GET':
        notices = load_json(NOTICES_FILE)
        return jsonify({'success': True, 'notices': notices})
    
    elif request.method == 'POST':
        data = request.json
        title = data.get('title')
        content = data.get('content')
        
        if not title or not content:
            return jsonify({'success': False, 'message': '제목과 내용을 모두 입력해주세요'}), 400
        
        notices = load_json(NOTICES_FILE)
        notice = {
            'id': str(uuid.uuid4()),
            'title': title,
            'content': content,
            'created_at': datetime.now().isoformat()
        }
        notices.append(notice)
        save_json(NOTICES_FILE, notices)
        
        return jsonify({'success': True, 'message': '공지사항이 등록되었습니다', 'notice': notice})

@app.route('/api/admin/notices/<notice_id>', methods=['PUT', 'DELETE'])
@guide_or_admin_required
def update_delete_notice(notice_id):
    """공지사항 수정/삭제"""
    notices = load_json(NOTICES_FILE)
    
    if request.method == 'PUT':
        data = request.json
        title = data.get('title')
        content = data.get('content')
        
        if not title or not content:
            return jsonify({'success': False, 'message': '제목과 내용을 모두 입력해주세요'}), 400
        
        for notice in notices:
            if notice['id'] == notice_id:
                notice['title'] = title
                notice['content'] = content
                notice['updated_at'] = datetime.now().isoformat()
                save_json(NOTICES_FILE, notices)
                return jsonify({'success': True, 'message': '공지사항이 수정되었습니다'})
        
        return jsonify({'success': False, 'message': '공지사항을 찾을 수 없습니다'}), 404
    
    elif request.method == 'DELETE':
        notices = [n for n in notices if n['id'] != notice_id]
        save_json(NOTICES_FILE, notices)
        return jsonify({'success': True, 'message': '공지사항이 삭제되었습니다'})

@app.route('/api/notices', methods=['GET'])
def get_notices():
    """공지사항 조회 (공개)"""
    notices = load_json(NOTICES_FILE)
    return jsonify({'success': True, 'notices': notices})

@app.route('/uploads/<filename>')
def uploaded_file(filename):
    """업로드된 파일 제공"""
    return send_from_directory(app.config['UPLOAD_FOLDER'], filename)

# ==================== 디스코드 동기화 API ====================

@app.route('/api/discord/sync-status/<user_id>', methods=['GET'])
def get_sync_status(user_id):
    """디스코드 동기화 상태 확인 (공개)"""
    sync_data_file = os.path.join(DATA_DIR, 'discord_sync.json')
    sync_data = load_json(sync_data_file)
    
    is_synced = user_id in sync_data and sync_data[user_id].get('synced', False)
    
    return jsonify({
        'success': True,
        'is_synced': is_synced,
        'data': sync_data.get(user_id, {}) if is_synced else None
    })

# ==================== 디스코드 봇 관리 ====================

def run_bot_in_thread():
    """별도 스레드에서 디스코드 봇 실행"""
    global bot_loop, bot_running
    
    try:
        # discord_bot 모듈 임포트
        import discord_bot
        
        # 새로운 이벤트 루프 생성
        bot_loop = asyncio.new_event_loop()
        asyncio.set_event_loop(bot_loop)
        
        bot_running = True
        print("🤖 디스코드 봇을 시작합니다...")
        
        # 봇 시작
        bot_loop.run_until_complete(discord_bot.start_bot())
    except ImportError:
        print("⚠️ discord.py가 설치되지 않았습니다. 디스코드 봇을 사용하려면 'pip install discord.py' 를 실행하세요.")
        bot_running = False
    except Exception as e:
        print(f"❌ 디스코드 봇 시작 실패: {str(e)}")
        bot_running = False
    finally:
        # 남은 태스크 정리
        if bot_loop and not bot_loop.is_closed():
            try:
                # 모든 미완료 태스크 취소
                pending = asyncio.all_tasks(bot_loop)
                for task in pending:
                    task.cancel()
                
                # 취소된 태스크들이 완료될 때까지 대기
                if pending:
                    bot_loop.run_until_complete(asyncio.gather(*pending, return_exceptions=True))
            except Exception:
                pass
            finally:
                bot_loop.close()

def start_discord_bot():
    """디스코드 봇 시작"""
    global bot_thread
    
    # 설정 확인
    settings = load_json(SETTINGS_FILE)
    discord_config = settings.get('discord', {})
    
    if not discord_config.get('bot_token'):
        print("⚠️ 디스코드 봇 토큰이 설정되지 않았습니다. 봇을 시작하지 않습니다.")
        print("   data/settings.json에서 discord.bot_token을 설정해주세요.")
        return
    
    bot_thread = threading.Thread(target=run_bot_in_thread, daemon=True)
    bot_thread.start()

def stop_discord_bot():
    """디스코드 봇 종료"""
    global bot_loop, bot_running
    
    if not bot_running:
        return
    
    if bot_loop and not bot_loop.is_closed():
        print("🤖 디스코드 봇을 종료합니다...")
        try:
            import discord_bot
            
            # 봇 종료 태스크를 이벤트 루프에 추가
            future = asyncio.run_coroutine_threadsafe(discord_bot.stop_bot(), bot_loop)
            try:
                future.result(timeout=5)  # 5초 대기
            except TimeoutError:
                print("⚠️ 봇 종료 시간 초과")
            except Exception as e:
                print(f"⚠️ 봇 종료 중 오류: {str(e)}")
            
            bot_running = False
            print("✅ 봇 종료 완료")
        except Exception as e:
            print(f"⚠️ 봇 종료 처리 중 오류: {str(e)}")
            bot_running = False

def signal_handler(sig, frame):
    """종료 시그널 핸들러"""
    print("\n🛑 서버를 종료합니다...")
    stop_discord_bot()
    sys.exit(0)

# 시그널 핸들러 등록
signal.signal(signal.SIGINT, signal_handler)
signal.signal(signal.SIGTERM, signal_handler)

# ==================== 캘린더 API ====================

@app.route('/api/events', methods=['GET'])
def get_events():
    """캘린더 이벤트 조회 (공개)"""
    events = load_json(EVENTS_FILE)
    return jsonify({'success': True, 'events': events})

@app.route('/api/events', methods=['POST'])
@token_required
def add_event():
    """캘린더 이벤트 추가 (관리자 또는 승인된 가이드만)"""
    user_id = request.user['user_id']
    user_type = request.user.get('user_type', 'user')
    
    # 관리자 확인
    if user_type != 'admin':
        # 승인된 가이드 확인
        guide_apps = load_json(GUIDE_APPLICATIONS_FILE)
        is_approved_guide = False
        for app in guide_apps:
            if (app['contact'] == user_id or app['contact'].replace('-', '') == user_id) and app['status'] == 'approved':
                is_approved_guide = True
                break
        
        if not is_approved_guide:
            return jsonify({'success': False, 'message': '권한이 없습니다. 관리자 또는 승인된 가이드만 일정을 추가할 수 있습니다.'}), 403
    
    data = request.json
    title = data.get('title')
    date = data.get('date')
    description = data.get('description', '')
    
    if not title or not date:
        return jsonify({'success': False, 'message': '제목과 날짜를 입력해주세요'}), 400
    
    events = load_json(EVENTS_FILE)
    event = {
        'id': str(uuid.uuid4()),
        'title': title,
        'date': date,
        'description': description,
        'created_by': user_id,
        'created_at': datetime.now().isoformat()
    }
    events.append(event)
    save_json(EVENTS_FILE, events)
    
    return jsonify({'success': True, 'message': '일정이 추가되었습니다', 'event': event})

@app.route('/api/events/<event_id>', methods=['DELETE'])
@token_required
def delete_event(event_id):
    """캘린더 이벤트 삭제 (관리자 또는 승인된 가이드만)"""
    user_id = request.user['user_id']
    user_type = request.user.get('user_type', 'user')
    
    # 관리자 확인
    if user_type != 'admin':
        # 승인된 가이드 확인
        guide_apps = load_json(GUIDE_APPLICATIONS_FILE)
        is_approved_guide = False
        for app in guide_apps:
            if (app['contact'] == user_id or app['contact'].replace('-', '') == user_id) and app['status'] == 'approved':
                is_approved_guide = True
                break
        
        if not is_approved_guide:
            return jsonify({'success': False, 'message': '권한이 없습니다'}), 403
    
    events = load_json(EVENTS_FILE)
    events = [e for e in events if e['id'] != event_id]
    save_json(EVENTS_FILE, events)
    
    return jsonify({'success': True, 'message': '일정이 삭제되었습니다'})

# ==================== 문의하기 API ====================

@app.route('/api/inquiries', methods=['GET'])
@token_required
def get_my_inquiries():
    """내 문의 내역 조회"""
    user_id = request.user['user_id']
    inquiries = load_json(INQUIRIES_FILE)
    
    # 사용자의 문의만 필터링
    my_inquiries = [inq for inq in inquiries if inq['user_id'] == user_id]
    return jsonify({'success': True, 'inquiries': my_inquiries})

@app.route('/api/inquiries', methods=['POST'])
@token_required
def create_inquiry():
    """문의 작성"""
    user_id = request.user['user_id']
    data = request.json
    subject = data.get('subject')
    content = data.get('content')
    
    if not subject or not content:
        return jsonify({'success': False, 'message': '제목과 내용을 입력해주세요'}), 400
    
    inquiries = load_json(INQUIRIES_FILE)
    inquiry = {
        'id': str(uuid.uuid4()),
        'user_id': user_id,
        'subject': subject,
        'content': content,
        'status': 'pending',  # pending, answered
        'answer': '',
        'created_at': datetime.now().isoformat(),
        'answered_at': None
    }
    inquiries.append(inquiry)
    save_json(INQUIRIES_FILE, inquiries)
    
    return jsonify({'success': True, 'message': '문의가 등록되었습니다', 'inquiry': inquiry})

@app.route('/api/admin/inquiries', methods=['GET'])
@guide_or_admin_required
def get_all_inquiries():
    """모든 문의 조회 (관리자)"""
    inquiries = load_json(INQUIRIES_FILE)
    return jsonify({'success': True, 'inquiries': inquiries})

@app.route('/api/admin/inquiries/<inquiry_id>', methods=['PUT'])
@guide_or_admin_required
def answer_inquiry(inquiry_id):
    """문의 답변 (관리자)"""
    data = request.json
    answer = data.get('answer')
    
    if not answer:
        return jsonify({'success': False, 'message': '답변 내용을 입력해주세요'}), 400
    
    inquiries = load_json(INQUIRIES_FILE)
    for inquiry in inquiries:
        if inquiry['id'] == inquiry_id:
            inquiry['answer'] = answer
            inquiry['status'] = 'answered'
            inquiry['answered_at'] = datetime.now().isoformat()
            save_json(INQUIRIES_FILE, inquiries)
            return jsonify({'success': True, 'message': '답변이 등록되었습니다'})
    
    return jsonify({'success': False, 'message': '문의를 찾을 수 없습니다'}), 404

@app.route('/api/admin/inquiries/<inquiry_id>', methods=['DELETE'])
@guide_or_admin_required
def delete_inquiry(inquiry_id):
    """문의 삭제 (관리자)"""
    inquiries = load_json(INQUIRIES_FILE)
    inquiries = [inq for inq in inquiries if inq['id'] != inquiry_id]
    save_json(INQUIRIES_FILE, inquiries)
    return jsonify({'success': True, 'message': '문의가 삭제되었습니다'})

# ==================== 디스코드 OAuth2 ====================

def load_discord_config():
    """디스코드 설정 로드"""
    global DISCORD_CLIENT_ID, DISCORD_CLIENT_SECRET
    settings = load_json(SETTINGS_FILE)
    discord_config = settings.get('discord', {})
    DISCORD_CLIENT_ID = discord_config.get('oauth_client_id')
    DISCORD_CLIENT_SECRET = discord_config.get('oauth_client_secret')

@app.route('/api/discord/login-url', methods=['GET'])
@token_required
def get_discord_login_url():
    """디스코드 로그인 URL 생성"""
    load_discord_config()
    
    if not DISCORD_CLIENT_ID:
        return jsonify({'success': False, 'message': '디스코드 OAuth가 설정되지 않았습니다'}), 500
    
    # 사용자 contact를 state로 전달
    user_contact = request.user.get('user_id')
    
    params = {
        'client_id': DISCORD_CLIENT_ID,
        'redirect_uri': DISCORD_REDIRECT_URI,
        'response_type': 'code',
        'scope': 'identify',
        'state': user_contact
    }
    
    url = f"{DISCORD_OAUTH_URL}?{urlencode(params)}"
    return jsonify({'success': True, 'url': url})

@app.route('/discord/callback')
def discord_callback():
    """디스코드 OAuth2 콜백"""
    code = request.args.get('code')
    state = request.args.get('state')  # user contact
    
    if not code:
        return redirect('/')
    
    load_discord_config()
    
    # Access Token 교환
    data = {
        'client_id': DISCORD_CLIENT_ID,
        'client_secret': DISCORD_CLIENT_SECRET,
        'grant_type': 'authorization_code',
        'code': code,
        'redirect_uri': DISCORD_REDIRECT_URI
    }
    
    headers = {
        'Content-Type': 'application/x-www-form-urlencoded'
    }
    
    try:
        # 토큰 요청
        token_response = requests.post(DISCORD_TOKEN_URL, data=data, headers=headers)
        token_json = token_response.json()
        
        if 'access_token' not in token_json:
            return redirect('/mypage?error=discord_auth_failed')
        
        access_token = token_json['access_token']
        
        # 사용자 정보 가져오기
        user_headers = {
            'Authorization': f"Bearer {access_token}"
        }
        
        user_response = requests.get(f"{DISCORD_API_ENDPOINT}/users/@me", headers=user_headers)
        user_data = user_response.json()
        
        discord_id = user_data.get('id')
        discord_username = user_data.get('username')
        
        if not discord_id:
            return redirect('/mypage?error=discord_user_failed')
        
        # 신청서에 디스코드 ID 저장
        if state:  # state에 user contact가 있음
            # 플레이어 신청서 확인
            player_apps = load_json(PLAYER_APPLICATIONS_FILE)
            updated = False
            
            for app in player_apps:
                if app['contact'] == state:
                    app['discord_id'] = discord_id
                    app['discord_username'] = discord_username
                    app['updated_at'] = datetime.now().isoformat()
                    updated = True
                    break
            
            if updated:
                save_json(PLAYER_APPLICATIONS_FILE, player_apps)
            else:
                # 가이드 신청서 확인
                guide_apps = load_json(GUIDE_APPLICATIONS_FILE)
                for app in guide_apps:
                    if app['contact'] == state:
                        app['discord_id'] = discord_id
                        app['discord_username'] = discord_username
                        app['updated_at'] = datetime.now().isoformat()
                        save_json(GUIDE_APPLICATIONS_FILE, guide_apps)
                        break
        
        return redirect('/mypage?discord_connected=true')
    
    except Exception as e:
        print(f"디스코드 OAuth 오류: {str(e)}")
        return redirect('/mypage?error=discord_error')

@app.route('/api/discord/check-connection', methods=['GET'])
@token_required
def check_discord_connection():
    """디스코드 연동 상태 확인"""
    user_contact = request.user.get('user_id')
    
    # 플레이어 신청서 확인
    player_apps = load_json(PLAYER_APPLICATIONS_FILE)
    for app in player_apps:
        discord_id = app.get('discord_id', '').strip()
        if app['contact'] == user_contact and discord_id:
            settings = load_json(SETTINGS_FILE)
            discord_config = settings.get('discord', {})
            return jsonify({
                'success': True,
                'connected': True,
                'discord_username': app.get('discord_username', '알 수 없음'),
                'server_invite_url': discord_config.get('server_invite_url', '')
            })
    
    # 가이드 신청서 확인
    guide_apps = load_json(GUIDE_APPLICATIONS_FILE)
    for app in guide_apps:
        discord_id = app.get('discord_id', '').strip()
        if app['contact'] == user_contact and discord_id:
            settings = load_json(SETTINGS_FILE)
            discord_config = settings.get('discord', {})
            return jsonify({
                'success': True,
                'connected': True,
                'discord_username': app.get('discord_username', '알 수 없음'),
                'server_invite_url': discord_config.get('server_invite_url', '')
            })
    
    return jsonify({'success': True, 'connected': False})

# ==================== 상점 API ====================

@app.route('/api/shop/items', methods=['GET'])
def get_shop_items():
    """상점 상품 목록 조회 (판매 중인 상품만)"""
    try:
        shop_items = load_json(SHOP_FILE)
        # 판매 중인 상품만 필터링
        active_items = [item for item in shop_items if item.get('status', 'active') == 'active']
        return jsonify({'success': True, 'items': active_items})
    except Exception as e:
        logging.error(f"상점 상품 조회 오류: {str(e)}")
        return jsonify({'success': False, 'message': '상품 목록을 불러오는데 실패했습니다'}), 500

@app.route('/api/shop/items/all', methods=['GET'])
@admin_required
def get_all_shop_items():
    """모든 상점 상품 조회 (관리자 전용)"""
    try:
        shop_items = load_json(SHOP_FILE)
        return jsonify({'success': True, 'items': shop_items})
    except Exception as e:
        logging.error(f"상점 상품 조회 오류: {str(e)}")
        return jsonify({'success': False, 'message': '상품 목록을 불러오는데 실패했습니다'}), 500

@app.route('/api/shop/items', methods=['POST'])
@admin_required
def add_shop_item():
    """상점 상품 등록"""
    try:
        data = request.get_json()
        
        # 필수 필드 확인
        required_fields = ['title', 'description', 'price', 'command']
        for field in required_fields:
            if not data.get(field):
                return jsonify({'success': False, 'message': f'{field} 필드는 필수입니다'}), 400
        
        # 가격 검증
        try:
            price = float(data['price'])
            if price <= 0:
                return jsonify({'success': False, 'message': '가격은 0보다 커야 합니다'}), 400
        except ValueError:
            return jsonify({'success': False, 'message': '올바른 가격을 입력해주세요'}), 400
        
        shop_items = load_json(SHOP_FILE)
        
        # 새 상품 생성
        new_item = {
            'id': str(uuid.uuid4()),
            'title': data['title'].strip(),
            'description': data['description'].strip(),
            'price': price,
            'command': data['command'].strip(),
            'status': 'active',
            'created_at': datetime.now().isoformat(),
            'updated_at': datetime.now().isoformat()
        }
        
        shop_items.append(new_item)
        save_json(SHOP_FILE, shop_items)
        
        logging.info(f"상품 등록 완료: {new_item['title']} (ID: {new_item['id']})")
        return jsonify({'success': True, 'message': '상품이 등록되었습니다', 'item': new_item})
    
    except Exception as e:
        logging.error(f"상품 등록 오류: {str(e)}")
        return jsonify({'success': False, 'message': '상품 등록에 실패했습니다'}), 500

@app.route('/api/shop/items/<item_id>', methods=['PUT'])
@admin_required
def update_shop_item(item_id):
    """상점 상품 정보 수정"""
    try:
        data = request.get_json()
        shop_items = load_json(SHOP_FILE)
        
        # 상품 찾기
        item_index = None
        for i, item in enumerate(shop_items):
            if item['id'] == item_id:
                item_index = i
                break
        
        if item_index is None:
            return jsonify({'success': False, 'message': '상품을 찾을 수 없습니다'}), 404
        
        # 수정할 필드만 업데이트
        if 'title' in data:
            shop_items[item_index]['title'] = data['title'].strip()
        
        if 'description' in data:
            shop_items[item_index]['description'] = data['description'].strip()
        
        if 'price' in data:
            try:
                price = float(data['price'])
                if price <= 0:
                    return jsonify({'success': False, 'message': '가격은 0보다 커야 합니다'}), 400
                shop_items[item_index]['price'] = price
            except ValueError:
                return jsonify({'success': False, 'message': '올바른 가격을 입력해주세요'}), 400
        
        if 'command' in data:
            shop_items[item_index]['command'] = data['command'].strip()
        
        if 'status' in data:
            if data['status'] not in ['active', 'inactive']:
                return jsonify({'success': False, 'message': '올바른 상태값이 아닙니다'}), 400
            shop_items[item_index]['status'] = data['status']
        
        shop_items[item_index]['updated_at'] = datetime.now().isoformat()
        
        save_json(SHOP_FILE, shop_items)
        
        logging.info(f"상품 수정 완료: {shop_items[item_index]['title']} (ID: {item_id})")
        return jsonify({'success': True, 'message': '상품 정보가 수정되었습니다', 'item': shop_items[item_index]})
    
    except Exception as e:
        logging.error(f"상품 수정 오류: {str(e)}")
        return jsonify({'success': False, 'message': '상품 수정에 실패했습니다'}), 500

@app.route('/api/shop/items/<item_id>', methods=['DELETE'])
@admin_required
def delete_shop_item(item_id):
    """상점 상품 삭제"""
    try:
        shop_items = load_json(SHOP_FILE)
        
        # 상품 찾기
        item_index = None
        for i, item in enumerate(shop_items):
            if item['id'] == item_id:
                item_index = i
                break
        
        if item_index is None:
            return jsonify({'success': False, 'message': '상품을 찾을 수 없습니다'}), 404
        
        deleted_item = shop_items.pop(item_index)
        save_json(SHOP_FILE, shop_items)
        
        logging.info(f"상품 삭제 완료: {deleted_item['title']} (ID: {item_id})")
        return jsonify({'success': True, 'message': '상품이 삭제되었습니다'})
    
    except Exception as e:
        logging.error(f"상품 삭제 오류: {str(e)}")
        return jsonify({'success': False, 'message': '상품 삭제에 실패했습니다'}), 500

@app.route('/api/shop/balance', methods=['GET'])
@token_required
def get_player_balance_api():
    """플레이어 잔액 조회"""
    try:
        user_contact = request.user.get('user_id')
        
        # 마인크래프트 ID 조회
        minecraft_id = get_minecraft_id_from_contact(user_contact)
        
        if not minecraft_id:
            return jsonify({'success': False, 'message': '마인크래프트 닉네임을 찾을 수 없습니다'}), 404
        
        # 잔액 조회
        success, balance, error_msg = get_player_balance(minecraft_id)
        
        if success:
            return jsonify({'success': True, 'balance': balance, 'minecraft_id': minecraft_id})
        else:
            return jsonify({'success': False, 'message': error_msg, 'balance': 0}), 500
    
    except Exception as e:
        logging.error(f"잔액 조회 API 오류: {str(e)}")
        return jsonify({'success': False, 'message': '잔액 조회에 실패했습니다', 'balance': 0}), 500

@app.route('/api/shop/purchase', methods=['POST'])
@token_required
def purchase_shop_item():
    """상품 구매"""
    try:
        data = request.get_json()
        item_id = data.get('item_id')
        
        if not item_id:
            return jsonify({'success': False, 'message': '상품 ID가 필요합니다'}), 400
        
        user_contact = request.user.get('user_id')
        
        # 마인크래프트 ID 조회
        minecraft_id = get_minecraft_id_from_contact(user_contact)
        
        if not minecraft_id:
            return jsonify({'success': False, 'message': '마인크래프트 닉네임을 찾을 수 없습니다'}), 404
        
        # 상품 정보 조회
        shop_items = load_json(SHOP_FILE)
        item = None
        for shop_item in shop_items:
            if shop_item['id'] == item_id:
                item = shop_item
                break
        
        if not item:
            return jsonify({'success': False, 'message': '상품을 찾을 수 없습니다'}), 404
        
        # 판매 중인 상품인지 확인
        if item.get('status', 'active') != 'active':
            return jsonify({'success': False, 'message': '현재 판매 중이지 않은 상품입니다'}), 400
        
        # 플레이어 온라인 상태 확인 (돈 차감 전에 먼저 확인)
        if not is_player_online(minecraft_id):
            return jsonify({
                'success': False, 
                'message': f'마인크래프트 서버에 접속되어 있지 않습니다. 게임에 접속한 후 구매해주세요.'
            }), 400
        
        # 잔액 조회
        balance_success, balance, balance_error = get_player_balance(minecraft_id)
        
        if not balance_success:
            return jsonify({'success': False, 'message': f'잔액 조회 실패: {balance_error}'}), 500
        
        # 디버깅 로그
        logging.info(f"구매 시도 - 상품: {item['title']}, 가격: {item['price']}, 현재 잔액: {balance}, 타입: {type(balance)}")
        
        # 잔액 확인 (명시적 float 변환)
        balance = float(balance)
        item_price = float(item['price'])
        
        if balance < item_price:
            return jsonify({
                'success': False, 
                'message': f'잔액이 부족합니다. (현재 잔액: {balance:,.0f}원, 필요 금액: {item_price:,.0f}원)'
            }), 400
        
        # 돈 차감
        take_success, take_message = take_player_money(minecraft_id, item['price'])
        
        if not take_success:
            return jsonify({'success': False, 'message': f'결제 실패: {take_message}'}), 500
        
        # 아이템 지급
        item_success, item_message = execute_item_command(minecraft_id, item['command'])
        
        if not item_success:
            # 아이템 지급 실패 시 돈 환불
            logging.error(f"아이템 지급 실패, 환불 시도: {minecraft_id} - {item['title']} ({item['price']}원)")
            refund_success, refund_message = give_player_money(minecraft_id, item['price'])
            
            if refund_success:
                logging.info(f"환불 성공: {minecraft_id} - {item['price']}원")
                return jsonify({
                    'success': False, 
                    'message': f'아이템 지급에 실패하여 자동으로 환불되었습니다. ({item_message})'
                }), 500
            else:
                logging.error(f"환불 실패: {minecraft_id} - {refund_message}")
                return jsonify({
                    'success': False, 
                    'message': f'아이템 지급 및 환불 모두 실패했습니다. 관리자에게 문의하세요. (오류: {item_message})'
                }), 500
        
        # 구매 내역 로그
        logging.info(f"상품 구매 완료: {minecraft_id} -> {item['title']} ({item['price']}원)")
        
        return jsonify({
            'success': True, 
            'message': f'{item["title"]} 구매가 완료되었습니다!',
            'item': item,
            'remaining_balance': balance - item['price']
        })
    
    except Exception as e:
        logging.error(f"상품 구매 오류: {str(e)}")
        return jsonify({'success': False, 'message': '상품 구매에 실패했습니다'}), 500


if __name__ == '__main__':
    init_data_files()
    
    # 디스코드 봇 시작
    start_discord_bot()
    
    # Flask 서버 시작
    try:
        print("🌐 Flask 서버를 시작합니다...")
        app.run(host='0.0.0.0', port=5000, debug=False, use_reloader=False)
    finally:
        # 종료 시 봇도 종료
        stop_discord_bot()
