# Gather｜婚禮當日網站

繁體中文、手機優先的婚禮網站，使用 Flask + SQLite + Gunicorn，透過 Docker Compose 在 localhost 提供 HTTP，公開 HTTPS 由你部署的 Cloudflare Tunnel 處理。沒有第三方帳號、CDN 或外部字型依賴。`.env` 只需填寫 `DOMAIN`；管理員及工作階段密鑰會在持久化資料卷內建立。

## 功能

### 設計與互動體驗
- **中西合璧（香港）喜慶視覺**：象牙宣紙、故宮朱紅、絲絨酒紅、燙金與翠玉配色；原創 SVG 雙喜「囍」燙金火漆印、中式回紋四角飾、月門拱門、祥雲金絲、宮燈與同心結圖樣。零外部 CDN 或第三方字型依賴，完全相容嚴格 CSP。
- **Apple 網站式滾動動畫**：頂部燙金閱讀進度條、3D 喜帖信箋滾動／輕觸啟封、深酒紅黏性（sticky）逐行亮起婚書誓約、時間軸滾動填滿金線與點亮節點、月門拱門微縮放、相愛歷程卡片視差、章節金絲與牡丹綻放過渡，以及 32 枚可重用牡丹花瓣與金箔物理飄落池。完整支援原生觸控滾動與 `prefers-reduced-motion: reduce`。
- **手機與網頁端適配**：響應式排版涵蓋手機（含 iOS safe-area 適配與防自動縮放字級）、平板與桌面端，後臺亦提供手機頂部登出按鈕與可橫向滑動的導覽列。

### 賓客端功能
- 每位賓客擁有不可預測的 UUID 專屬連結及 PNG QR code，公開封面 `/` 不洩露場地地址與私人資訊。
- **專屬入席卡**：一覽賓客姓名、預留席次、出席回覆狀態、現場簽到狀態與個人提醒。
- **婚禮資訊與導航**：中英文新人姓名、農曆日期、即時婚禮倒數、場地與宴會廳、衣著建議、交通指引、當日聯絡人、Google Maps／Apple Maps 導航、一鍵複製地址，以及 `.ics` 行事曆下載（`Asia/Hong_Kong` 時區）。
- **當日流程、我們的故事與拍照時刻**：清楚顯示個人獲分配的合照組別、時間與地點。
- **線上出席回覆（RSVP）**：支援出席／未克出席、出席人數、飲食需求快速標籤（素食、不吃牛、不吃海鮮等）與悄悄話留言，並可隨時更新（後臺可開關）。
- **喜慶祝福牆**：選擇吉祥印章（百年好合、永結同心、白頭到老等）張貼祝福留言。
- **幸運大抽獎（`/games/lottery`）**：開放登記後可一鍵領取專屬 4 位數吉祥號碼（自動避開數字 4）並自動完成現場簽到；頁面自動即時輪詢顯示登記人數、最新得獎名單與中獎通知。

### 管理員後臺（`/admin`）
- **籌備總覽**：即時統計受邀組數、確認出席人數、已簽到人數、拍照組別、祝福留言與掃碼／抽獎狀態。
- **賓客與席次管理**：建立、編輯、刪除賓客；搜尋與狀態篩選（全部／已出席／待回覆／未克／已簽到／未簽到）；一鍵現場簽到／取消簽到；一鍵複製專屬連結；**席次分配總覽**（按桌統計人數與飲食需求）；**CSV 批量匯入**（含範本下載，自動建立新拍照組別）與 **CSV 匯出**（含公式注入防護）；單張或整批 ZIP QR code 下載；**列印名單**樣式。
- **拍照組別管理**：建立、編輯、刪除與排序，卡片直接顯示成員人數與名單及簽到狀態。
- **祝福牆管理與大螢幕**：切換自動公開或手動審核、核准／隱藏／刪除留言，並提供全螢幕 **祝福牆大螢幕（`/admin/wishes/screen`）** 即時輪播最新祝福。
- **幸運大抽獎管理與大螢幕**：控制登記狀態（準備中／開放登記／截止登記）與重複中獎開關；管理獎品與名額；使用 `secrets.choice` 密碼學隨機開獎（可選抽獎池：已登記／已簽到／全部賓客）；標記已領獎、撤銷或重設紀錄；提供全螢幕 **大螢幕抽獎頁（`/admin/lottery/screen`）** 含滾輪動畫與紅金彩帶效果。
- **品牌、婚禮資訊與現場模式**：即時修改品牌名稱與標語、中英文新人資料、婚書誓約、行程、我們的故事；統一切換 QR code 掃碼模式（婚禮邀請函／幸運大抽獎／自訂 `/games/` 路由）；支援**變更管理員密碼**。
- **安全性**：密碼雜湊、CSRF（支援表單與 `X-CSRF-Token` JSON 請求）、登入與祝福限速、HTTP-only session、HTTPS secure cookie、嚴格 CSP（無內聯 `style`／`script`）與 HTML 自動跳脫。

## 正式部署

需要安裝 Docker Engine 與 Docker Compose plugin 的主機。Cloudflare Tunnel 由你另外設定；此 Compose 只啟動網站，不包含 cloudflared。網站只綁定主機的 `127.0.0.1`，不需要為網站開放對外的 80／443 或 8001 連接埠。

```bash
cp .env.example .env
```

編輯 `.env`，只有一行：

```dotenv
DOMAIN=wedding.example.com
```

填寫實際網域，不要加 `https://`、路徑或尾端斜線。正式部署後請保持網域不變，以免已印製的 QR code 連不到原址。

```bash
docker compose up -d --build
docker compose ps
```

預設本機入口為 `http://127.0.0.1:8001`。連接埠直接在 `compose.yaml` 設定：

```yaml
ports:
  - "127.0.0.1:8001:8000"
```

修改左側 `8001` 為你要的主機連接埠，右側 `8000` 是容器內部連接埠，保持不變。修改後重新執行 `docker compose up -d`。

### Cloudflare Tunnel

在主機上運行 cloudflared，將公開 hostname（與 `.env` 的 `DOMAIN` 相同）對應到 HTTP service `http://127.0.0.1:8001`。若更換主機連接埠，也需同步修改 Tunnel 的 service URL。

```text
賓客 → https://你的網域 → Cloudflare Tunnel → http://127.0.0.1:8001 → app:8000
```

若 cloudflared 運行在另一個容器，該容器的 `localhost` 不是主機。可讓 cloudflared 加入本專案的 Docker network，並將 service URL 設為 `http://app:8000`；不要使用該容器內的 `127.0.0.1:8001`。

公開入口為 `https://你的網域`，後臺為 `https://你的網域/admin`。QR code 一律使用 `.env` 的公開網域，不會使用本機連接埠。當 `DOMAIN` 為正式網域，session cookie 保持 `Secure`，請透過 Tunnel 的 HTTPS 網址初始化及登入後臺。登入限速使用 Tunnel 提供的 `CF-Connecting-IP`；此信任建立在 origin 僅供本機／可信任 Tunnel 存取，不要將 app 直接公開至網際網路。

### 首次建立管理員

透過主機終端取得一次性設定碼：

```bash
docker compose exec app cat /app/data/setup.token
```

開啟 `https://你的網域/admin/setup`，輸入設定碼，設定帳號與至少 12 個字元的密碼。建立完成後設定碼檔案會刪除，初始化頁不再接受新管理員。設定碼相當於初始化權限，勿轉寄給賓客。

網站品牌名稱、品牌標語、完整瀏覽器頁籤標題及後臺名稱，都可以在首次 `/admin/setup` 設定，之後也可在後臺「網站名稱與標語」隨時修改。設定儲存在資料庫並立即生效，`.env` 仍只需 `DOMAIN`。已建立管理員的網站直接從後臺修改，不需要重新初始化；舊資料庫會自動使用預設值補足新增欄位，既有婚禮資料保留。

登入後依序：

1. 在「婚禮資訊」替換示範新人姓名、日期、場地地址、祝福文字及行程。
2. 新增拍照組別，設定時間、地點、排序。
3. 新增賓客並勾選所屬組別，填寫桌號及提醒。
4. 下載 QR code，實際用手機掃描確認後再印製。
5. 現場需要時切換「現場跳轉模式」。

### 本機 Docker 測試

尚未建立 Tunnel 時，可暫時將 `.env` 設為 `DOMAIN=localhost:8001`，啟動後使用 `http://localhost:8001` 測試完整登入流程。若修改 Compose 的主機連接埠，這裡也需一致。本機模式的 QR code 僅供本機測試，手機無法用 localhost 連到主機。

正式啟用前將 `DOMAIN` 改回公開網域，重新執行 `docker compose up -d`，再產生並印製正式 QR code。

## 掃碼與擴充規則

```text
https://domain/賓客UUID  ← 永久寫入 QR code 的網址
            │ 每次掃描讀取後臺設定，302 + Cache-Control: no-store
            ├─ wedding → /invitation/賓客UUID
            ├─ lottery → /games/lottery?guest=賓客UUID
            └─ custom  → /games/你新增的路由?guest=賓客UUID
```

已開啟的頁面不會被強制跳轉；賓客再次掃碼才套用新模式。邀請函的直接網址仍可開啟。刪除賓客會讓其 QR code、邀請函及抽獎入口失效；編輯姓名不會改變 UUID。

`/games/lottery` 為完整的即時幸運大抽獎入口（含登記、吉祥號碼、即時輪詢與得獎顯示）；大螢幕開獎頁位於 `/admin/lottery/screen`，祝福牆大螢幕位於 `/admin/wishes/screen`（兩者皆需管理員登入）。日後亦可於 `app.py` 繼續擴充其他 `/games/` 路由，使用 `get_guest(request.args.get('guest', ''))` 驗證賓客。UUID 是持有即可存取的邀請憑證，切勿公開名單或連結；涉及獎品領取時應另做核驗。

### 舊版資料庫升級

從舊版更新時直接執行 `docker compose up -d --build` 即可。`app.py` 啟動時會自動透過 `init_db()` 補齊 `guests` 新增欄位（RSVP 與簽到）及 `wishes`、`lottery_prizes`、`lottery_entries`、`lottery_winners` 資料表，並以預設值補足 `settings` 新增鍵值，既有賓客、組別、設定與管理員帳號均會完整保留。

## 資料與備份

- `wedding_data`：SQLite 資料庫、session 密鑰、尚未使用的初始化碼。
- 更新程式用 `docker compose up -d --build`，既有資料保留。
- `docker compose down` 保留資料卷；**`docker compose down -v` 會刪除資料，請勿當成一般重啟命令使用。**

一致性離線備份（會短暫中斷服務）：

```bash
docker compose stop app
docker compose run --rm --no-deps --user root --entrypoint tar app -czf - -C /app data > wedding-backup.tar.gz
docker compose start app
```

請確認備份命令成功再保存檔案，並將備份存到主機以外的安全位置。備份包含個人資料與密鑰。

還原到相同專案的資料卷（會覆寫備份內的對應檔案，請先備份現有資料）：

```bash
docker compose stop app
docker compose run --rm --no-deps -T --user root --entrypoint sh app -c 'rm -f /app/data/wedding.db-wal /app/data/wedding.db-shm; tar -xzf - -C /app; chown -R wedding:wedding /app/data' < wedding-backup.tar.gz
docker compose start app
```

單一 app 服務的兩個 Gunicorn workers 共用 SQLite WAL，適合單場婚禮。不要跨主機共用 SQLite 或擴展為多個 app replicas；需要多主機時應遷移 PostgreSQL。工作階段期限為 8 小時，重啟保留密鑰與登入狀態。

## 開發及測試

需 Python 3.12+：

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m unittest discover -s tests -v
DOMAIN=localhost:8000 .venv/bin/flask --app app run --host 127.0.0.1 --port 8000
```

開啟 `http://localhost:8000`，初始化碼位於 `data/setup.token`。Flask 開發伺服器只適用於本機開發。測試使用臨時資料庫，不會修改 `data/`。

`requirements.in` 記錄直接依賴；`requirements.txt` 鎖定直接及間接依賴與雜湊。需要更新時可執行 `uv pip compile requirements.in -o requirements.txt --generate-hashes`。

專案結構：

```text
app.py                  路由、驗證、資料庫、QR code
static/style.css        響應式佈局與動畫
static/app.js           SVG 互動、賓客搜尋、操作確認
templates/              賓客、管理員、登入、等候頁
tests/test_app.py       功能及安全邊界整合測試
compose.yaml            localhost HTTP 連接埠 + app + 持久化資料卷
Dockerfile              非 root Gunicorn 容器
```

目前 21 項整合測試覆蓋初始化／登入／登出／變更密碼、權限與 CSRF、登入限速、賓客及組別操作、個人資料隔離、RSVP 與飲食需求、祝福牆審核與跳脫、幸運大抽獎完整流程（含防 UUID 洩露與重複中獎規則）、一鍵簽到與 CSV 匯入匯出、`.ics` 行事曆、擴充婚禮設定、舊版 SQLite 資料庫自動遷移、固定連結切換、QR code 與 ZIP，以及嚴格 CSP（零內聯樣式／腳本）。部署前仍建議在實際網域驗證 Cloudflare Tunnel、TLS，並在目標手機實際掃碼與檢查滾動動畫。
