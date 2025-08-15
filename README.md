## Jedai Customer Service Chatbot (Streamlit)

Bu proje `streamlit.py` ile çalışan, Ollama destekli bir müşteri hizmetleri sohbet arayüzü sunar. Kargo ve teknik servis sorguları için MySQL kullanır. Opsiyonel olarak Whisper ile ses→yazı, gTTS ile yazı→ses desteği içerir.

### Gereksinimler
- Python 3.10+
- MySQL 8+ (yerel veya uzak)
- Ollama
- Opsiyonel: FFmpeg (Whisper için), gTTS (Text-to-Speech)

### Kurulum
1) Bağımlılıklar
```
pip install -r requirements.txt
```

2) MySQL
- Varsayılan ortam değişkenleri:
  - `MYSQL_HOST=localhost`
  - `MYSQL_USER=root`
  - `MYSQL_PASSWORD=`
  - `MYSQL_DATABASE=teknofest`
- İsterseniz `teknofest` veritabanını oluşturun (tablolar uygulama açılışında otomatik yaratılır):
```
CREATE DATABASE teknofest CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
```
- Windows PowerShell için ortam değişkeni örneği:
```
setx MYSQL_HOST "localhost"
setx MYSQL_USER "root"
setx MYSQL_PASSWORD "parolaniz"
setx MYSQL_DATABASE "teknofest"
```

3) Ollama ve Model
```
ollama serve
ollama pull hf.co/ulasdesouza/jedai-customer-service-model-2:Q4_K_M
```

4) Opsiyonel Ses Bileşenleri
```
pip install openai-whisper audio-recorder-streamlit gTTS soundfile
```
FFmpeg yoksa Whisper için bellek içi yöntem kullanılmaya çalışılır, yine de FFmpeg önerilir.

### Çalıştırma
```
streamlit run streamlit.py
```

### Uygulama İçinde
- Sidebar
  - Model Ayarları: Ollama bağlantısını ve modelin kurulu olup olmadığını kontrol eder. Gerekirse `ollama pull` komutu gösterilir.
  - Function Calling Test: MySQL bağlantı testi.
  - Ses Tanıma: Whisper modelini yükleyip ses kaydını etkinleştirir (opsiyonel).
  - Sesli Yanıtlar (gTTS):
    - “Asistan yanıtlarını seslendir” ile otomatik oynatma.
    - “Yavaş okuma” ile daha yavaş TTS.
  - Düşünme Modu: Açıkken modele gönderilen her kullanıcı mesajının başına `\no_think` eklenir.
  - Sohbeti Temizle: Oturumu sıfırlar.

- Sohbet Alanı
  - Metin kutusuna yazıp gönderin.
  - Ses kaydı destekleniyorsa “Ses → Yazı → Gönder” ile otomatik transkripsiyon yapılır ve yanıt üretilir.
  - Asistan mesajlarında “Yanıtı seslendir” butonu ile tek seferlik seslendirme yapılabilir; otomatik seslendirme açıksa yanıtlar kendiliğinden çalınır.

- Çıktı Temizleme
  - Ekranda model yanıtlarındaki `<think>...</think>` blokları gizlenir.
  - TTS metni, markdown ve emojilerden arındırılarak okunur.

### teknikservis-mcp.py (kısa not)
`teknikservis-mcp.py` dosyası, FastMCP tabanlı bir MySQL MCP sunucusudur (kargom_nerede ve teknik_servis_takip araçlarını dışa açar). Yerel modellerde yerleşik tool calling desteği sınırlı olduğundan şu an uygulamada aktif kullanılmamaktadır. İleride destek geldiğinde kolayca entegre edilebilir. İstenirse bağımsız olarak şu şekilde başlatılabilir:
```
python teknikservis-mcp.py
```

### Sorun Giderme
- Ollama çalışmıyor uyarısı: `ollama serve` çalıştırın ve hedef modeli `ollama pull` ile indirin.
- MySQL bağlantı hatası: ortam değişkenlerini ve veritabanı erişimini kontrol edin; tablo oluşturma uygulama açılışında yapılır.
- Ses hataları: `openai-whisper`, `audio-recorder-streamlit`, `gTTS`, `soundfile` paketlerini kurun; mümkünse FFmpeg yükleyin.


