#!/usr/bin/env bash
# 下載 templates/README.md 列出的公開銀行表單範本（只供參考格式）。
# 用法：在 repo 根目錄執行  bash templates/download_templates.sh
set -u
cd "$(dirname "$0")"
UA="Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)"
failed=()
dl() {
  local name="$1" url="$2"
  if [ -s "$name" ]; then echo "已存在，略過：$name"; return; fi
  if curl -fsSL -m 60 -A "$UA" -o "$name.part" "$url" && head -c 5 "$name.part" | grep -q "%PDF"; then
    mv "$name.part" "$name"; echo "OK  $name"
  else
    rm -f "$name.part"; failed+=("$name  $url"); echo "失敗 $name"
  fi
}
dl "01_KYC_自然人投資風險屬性問卷_含高齡健康關懷.pdf" "https://www.cotabank.com.tw/web/wp-content/uploads/files/forms/invest_04.pdf"
dl "02_KYC_法人風險屬性調查表_含RR對照.pdf" "https://www.assetmanagement.hsbc.com.tw/assets/documents/intermediary/zh-TW/0cd1a3a0-2317-4984-9546-37e7d9edad37/cdd-suitability-e.pdf"
dl "03_KYC_企業衍生性商品客戶屬性評估問卷.pdf" "https://www.mizuhogroup.com/binaries/content/assets/pdf/taiwan/services/e-form/b-9_inquiry_202009.pdf"
dl "04_授信_企業徵信資料表_銀行公會統一格式.pdf" "https://www.cotabank.com.tw/web/wp-content/uploads/files/forms/loans_7.pdf"
dl "05_理財_客戶須知_理財服務篇.pdf" "https://www.cathaybk.com.tw/cathaybk/-/media/b47f2704f9bc43a486e3b9e30ba9e46e.pdf?sc_lang=en"
dl "06_開戶_存款業務總約定書.pdf" "https://www.taishinbank.com.tw/TSB/export/sites/TSB/files/deposit/D-11_1151009.pdf"
dl "07_開戶_綜合約定書.pdf" "https://cathaybk.com.tw/cathaybk/-/media/65b27fdd57ea431d99dbcdea92dc9765.pdf"
dl "08_開戶_法人戶開戶申請書_填寫範本.pdf" "https://bank.sinopac.com/MMA8/DocDownload/%E6%B3%95%E4%BA%BA%E6%88%B6%E9%96%8B%E6%88%B6%E7%94%B3%E8%AB%8B%E6%9B%B8%20(%E5%A1%AB%E5%AF%AB%E7%AF%84%E6%9C%AC).pdf"
dl "09_高齡_友善樂齡服務手冊.pdf" "https://bank.sinopac.com/sinopacBT/webevents/elderop2309/elderop2309.pdf"
dl "10_法規_公平對待客戶原則具體內容附表.pdf" "https://www.laws.taipei.gov.tw/lawatt/Law/A040390021002100-20220512-4000-001.pdf"
echo
if [ ${#failed[@]} -eq 0 ]; then echo "全部下載完成。"; else
  echo "以下沒下載到（網址可能失效，可用瀏覽器手動開）："; printf '  %s\n' "${failed[@]}"; fi
