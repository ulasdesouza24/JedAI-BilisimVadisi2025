#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
🤖 Jedai Customer Service Chatbot (Ollama + Function Calling)
- Ollama ile fine-tune modelden yanıt üretir
- Function calling ile kargo/teknik servis sorgularını DB'den çeker
- İsteğe bağlı: Whisper ile ses → yazı

Çalıştırma:
  streamlit run app.py

Gerekli ortam değişkenleri:
  MYSQL_HOST = localhost
  MYSQL_USER = root
  MYSQL_PASSWORD = halil200118.
  MYSQL_DATABASE = teknofest
"""

import streamlit as st
import requests
import json
import time
from datetime import datetime
import os
import io
import shutil
import tempfile
import uuid
import numpy as np
import mysql.connector
from typing import Optional
import re

# ---------------------------
# Opsiyonel bağımlılıklar
# ---------------------------
try:
    import whisper
    WHISPER_AVAILABLE = True
except ImportError:
    WHISPER_AVAILABLE = False

try:
    import soundfile as sf
    SOUND_FILE_AVAILABLE = True
except Exception:
    SOUND_FILE_AVAILABLE = False

try:
    from audio_recorder_streamlit import audio_recorder
    AUDIO_RECORDER_AVAILABLE = True
except ImportError:
    AUDIO_RECORDER_AVAILABLE = False

try:
    from gtts import gTTS
    GTTS_AVAILABLE = True
except ImportError:
    GTTS_AVAILABLE = False


# ---------------------------
# MySQL Database Functions
# ---------------------------
def get_mysql_connection():
    """MySQL bağlantısı"""
    MYSQL_HOST = os.getenv("MYSQL_HOST", "localhost")
    MYSQL_USER = os.getenv("MYSQL_USER", "root")
    MYSQL_PASSWORD = os.getenv("MYSQL_PASSWORD", "halil200118.")
    MYSQL_DATABASE = os.getenv("MYSQL_DATABASE", "teknofest")
    
    return mysql.connector.connect(
        host=MYSQL_HOST,
        user=MYSQL_USER,
        password=MYSQL_PASSWORD,
        database=MYSQL_DATABASE
    )

def create_tables():
    """Veritabanı tablolarını oluştur"""
    try:
        conn = get_mysql_connection()
        cursor = conn.cursor()
        
        # Kargo tablosu
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS kargolar (
            id INT AUTO_INCREMENT PRIMARY KEY,
            kargo_no VARCHAR(50) UNIQUE NOT NULL,
            alici_adi VARCHAR(100) NOT NULL,
            alici_telefon VARCHAR(20),
            adres TEXT,
            durum ENUM('hazirlanıyor', 'yolda', 'teslim_edildi', 'iptal') DEFAULT 'hazirlanıyor',
            olusturulma_tarihi TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            teslim_tarihi TIMESTAMP NULL,
            iptal_tarihi TIMESTAMP NULL,
            iptal_nedeni TEXT
        )
        """)
        
        # Teknik servis tablosu
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS teknik_servis (
            id INT AUTO_INCREMENT PRIMARY KEY,
            takip_no VARCHAR(50) UNIQUE NOT NULL,
            musteri_adi VARCHAR(100) NOT NULL,
            musteri_telefon VARCHAR(20),
            urun_adi VARCHAR(100) NOT NULL,
            urun_modeli VARCHAR(100),
            ariza_tanimi TEXT,
            durum ENUM('beklemede', 'inceleniyor', 'onarımda', 'tamamlandi', 'iptal') DEFAULT 'beklemede',
            tahmini_sure VARCHAR(50),
            maliyet DECIMAL(10,2),
            olusturulma_tarihi TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            tamamlanma_tarihi TIMESTAMP NULL
        )
        """)
        
        conn.commit()
        return True
        
    except Exception as e:
        st.error(f"Tablo oluşturma hatası: {e}")
        return False
    finally:
        cursor.close()
        conn.close()

def kargom_nerede(kargo_no: str = None, telefon: str = None, islem: str = "sorgula", iptal_nedeni: str = None) -> str:
    """Kargo takip sistemi"""
    try:
        if kargo_no:
            kargo_no = normalize_kargo_no_value(str(kargo_no))
        conn = get_mysql_connection()
        cursor = conn.cursor(dictionary=True)
        
        if islem == "iptal":
            if not kargo_no:
                return "Kargo iptal etmek için kargo numarası gerekli"
            
            cursor.execute("""
                UPDATE kargolar 
                SET durum = 'iptal', iptal_tarihi = NOW(), iptal_nedeni = %s 
                WHERE kargo_no = %s AND durum != 'teslim_edildi'
            """, (iptal_nedeni, kargo_no))
            
            if cursor.rowcount > 0:
                conn.commit()
                return f"Kargo {kargo_no} başarıyla iptal edildi. İptal nedeni: {iptal_nedeni}"
            else:
                return "Kargo bulunamadı veya zaten teslim edilmiş"
        
        else:  # sorgulama
            if kargo_no:
                cursor.execute("SELECT * FROM kargolar WHERE kargo_no = %s", (kargo_no,))
            elif telefon:
                cursor.execute("SELECT * FROM kargolar WHERE alici_telefon = %s", (telefon,))
            else:
                return "Sorgu için kargo numarası veya telefon numarası gerekli"
            
            sonuc = cursor.fetchall()
            
            if sonuc:
                kargo_bilgileri = []
                for kargo in sonuc:
                    durum_aciklama = {
                        'hazirlanıyor': 'Kargo hazırlanıyor',
                        'yolda': 'Kargo yolda',
                        'teslim_edildi': 'Kargo teslim edildi',
                        'iptal': 'Kargo iptal edildi'
                    }
                    
                    bilgi = f"""
Kargo No: {kargo['kargo_no']}
Alıcı: {kargo['alici_adi']}
Telefon: {kargo['alici_telefon']}
Adres: {kargo['adres']}
Durum: {durum_aciklama.get(kargo['durum'], kargo['durum'])}
Oluşturulma: {kargo['olusturulma_tarihi']}
"""
                    if kargo['teslim_tarihi']:
                        bilgi += f"Teslim: {kargo['teslim_tarihi']}\n"
                    if kargo['iptal_tarihi']:
                        bilgi += f"İptal: {kargo['iptal_tarihi']}\nİptal Nedeni: {kargo['iptal_nedeni']}\n"
                    
                    kargo_bilgileri.append(bilgi)
                
                return "\n".join(kargo_bilgileri)
            else:
                return "Kargo bulunamadı"
            
    except Exception as e:
        return f"Veritabanı hatası: {str(e)}"
    finally:
        cursor.close()
        conn.close()

def teknik_servis_takip(takip_no: str = None, telefon: str = None, islem: str = "sorgula", 
                       musteri_adi: str = None, urun_adi: str = None, urun_modeli: str = None, 
                       ariza_tanimi: str = None, tahmini_sure: str = None) -> str:
    """Teknik servis takip sistemi"""
    try:
        conn = get_mysql_connection()
        cursor = conn.cursor(dictionary=True)
        
        if islem == "yeni_talep":
            if not all([musteri_adi, telefon, urun_adi, ariza_tanimi]):
                return "Yeni talep için müşteri adı, telefon, ürün adı ve arıza tanımı gerekli"
            
            import random
            takip_no = f"TS{random.randint(100000, 999999)}"
            
            cursor.execute("""
                INSERT INTO teknik_servis 
                (takip_no, musteri_adi, musteri_telefon, urun_adi, urun_modeli, ariza_tanimi, tahmini_sure)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
            """, (takip_no, musteri_adi, telefon, urun_adi, urun_modeli, ariza_tanimi, tahmini_sure))
            
            conn.commit()
            return f"""
Teknik servis talebi oluşturuldu!

Takip Numarası: {takip_no}
Müşteri: {musteri_adi}
Telefon: {telefon}
Ürün: {urun_adi} {urun_modeli or ''}
Arıza: {ariza_tanimi}
Tahmini Süre: {tahmini_sure or 'Belirtilmedi'}
Durum: Beklemede

Bu takip numarası ile servisinizin durumunu sorgulayabilirsiniz.
"""
        
        else:  # sorgulama
            if takip_no:
                cursor.execute("SELECT * FROM teknik_servis WHERE takip_no = %s", (takip_no,))
            elif telefon:
                cursor.execute("SELECT * FROM teknik_servis WHERE musteri_telefon = %s ORDER BY olusturulma_tarihi DESC", (telefon,))
            else:
                return "Sorgu için takip numarası veya telefon numarası gerekli"
            
            sonuc = cursor.fetchall()
            
            if sonuc:
                servis_bilgileri = []
                for servis in sonuc:
                    durum_aciklama = {
                        'beklemede': 'Servis beklemede',
                        'inceleniyor': 'Ürün inceleniyor',
                        'onarımda': 'Ürün onarımda',
                        'tamamlandi': 'Servis tamamlandı',
                        'iptal': 'Servis iptal edildi'
                    }
                    
                    bilgi = f"""
Takip No: {servis['takip_no']}
Müşteri: {servis['musteri_adi']}
Telefon: {servis['musteri_telefon']}
Ürün: {servis['urun_adi']} {servis['urun_modeli'] or ''}
Arıza: {servis['ariza_tanimi']}
Durum: {durum_aciklama.get(servis['durum'], servis['durum'])}
Tahmini Süre: {servis['tahmini_sure'] or 'Belirtilmedi'}
Oluşturulma: {servis['olusturulma_tarihi']}
"""
                    if servis['maliyet']:
                        bilgi += f"Maliyet: {servis['maliyet']} TL\n"
                    if servis['tamamlanma_tarihi']:
                        bilgi += f"Tamamlanma: {servis['tamamlanma_tarihi']}\n"
                    
                    servis_bilgileri.append(bilgi)
                
                return "\n".join(servis_bilgileri)
            else:
                return "Servis kaydı bulunamadı"
            
    except Exception as e:
        return f"Veritabanı hatası: {str(e)}"
    finally:
        cursor.close()
        conn.close()


# ---------------------------
# Ollama API istemcisi
# ---------------------------
class OllamaClient:
    def __init__(self, base_url="http://localhost:11434"):
        self.base_url = base_url
        self.available_functions = {
            "kargom_nerede": kargom_nerede,
            "teknik_servis_takip": teknik_servis_takip
        }
    
    def check_connection(self):
        try:
            r = requests.get(f"{self.base_url}/api/version", timeout=5)
            return r.status_code == 200
        except:
            return False
    
    def get_models(self):
        try:
            r = requests.get(f"{self.base_url}/api/tags", timeout=10)
            if r.status_code == 200:
                data = r.json()
                return [m.get("name") or m.get("model") for m in data.get("models", [])]
            return []
        except:
            return []
    
    def generate_response(self, model, prompt, system_prompt=""):
        try:
            payload = {
                "model": model,
                "prompt": prompt,
                "system": system_prompt,
                "stream": False,
                "options": {
                    "num_predict": -1,
                    "temperature": 1.0,
                    "top_p": 0.8,
                    "repeat_penalty": 1.0
                }
            }
            r = requests.post(f"{self.base_url}/api/generate", json=payload, timeout=160)
            if r.status_code == 200:
                return r.json().get("response", "")
            return f"Hata: {r.status_code} - {r.text[:200]}"
        except Exception as e:
            return f"Bağlantı hatası: {e}"

    def process_query_with_functions(self, query: str, model: str) -> str:
        """Query'yi fonksiyon çağırma ile işle"""
        
        # Mevcut fonksiyonların açıklaması
        functions_description = """
Mevcut fonksiyonlar:
- kargom_nerede: Kargo takip ve iptal işlemleri (parametreler: kargo_no, telefon, islem='sorgula'/'iptal', iptal_nedeni)
- teknik_servis_takip: Teknik servis takip ve yeni talep (parametreler: takip_no, telefon, islem='sorgula'/'yeni_talep', musteri_adi, urun_adi, urun_modeli, ariza_tanimi, tahmini_sure)
"""

        initial_prompt = f"""
{functions_description}

Kullanıcı sorusu: {query}

Bu soruya yanıt vermek için hangi fonksiyonu kullanman gerekiyorsa, şu formatta belirt:
FUNCTION_CALL: fonksiyon_adı {"argüman_json"}

Eğer hiçbir fonksiyon gerekmiyorsa, doğrudan yanıt ver.
"""

        system_prompt = (
            "Sen profesyonel bir müşteri hizmetleri temsilcisisin. "
            "Gerekirse mevcut fonksiyonları kullan, sonra nazik bir yanıt ver."
        )

        initial_response = self.generate_response(model, initial_prompt, system_prompt)
        
        final_text = []
        
        # Fonksiyon çağırma kontrolü
        if "FUNCTION_CALL:" in initial_response:
            lines = initial_response.split('\n')
            for line in lines:
                if line.strip().startswith("FUNCTION_CALL:"):
                    try:
                        # Fonksiyon çağırmasını parse et
                        func_part = line.replace("FUNCTION_CALL:", "").strip()
                        func_name = func_part.split()[0]
                        func_args_str = func_part[len(func_name):].strip()
                        func_args = json.loads(func_args_str) if func_args_str else {}
                        
                        # Fonksiyonu çağır
                        if func_name in self.available_functions:
                            result = self.available_functions[func_name](**func_args)
                            final_text.append(f"[{func_name} fonksiyonu çağrıldı: {func_args}]")
                            
                            # Fonksiyon sonucu ile final yanıt
                            final_prompt = f"""
Kullanıcı sorusu: {query}

Fonksiyon sonucu:
{result}

Lütfen bu sistem verisini kullanarak, nazik bir müşteri temsilcisi gibi yanıt ver.
"""
                            
                            final_response = self.generate_response(model, final_prompt, system_prompt)
                            final_text.append(final_response)
                        else:
                            final_text.append(f"Bilinmeyen fonksiyon: {func_name}")
                        
                    except Exception as e:
                        final_text.append(f"Fonksiyon çağırma hatası: {e}")
        else:
            # Fonksiyon gerekmiyorsa direkt yanıt
            direct_prompt = f"Kullanıcı sorusu: {query}"
            final_response = self.generate_response(model, direct_prompt, system_prompt)
            final_text.append(final_response)

        return "\n".join(final_text)


# ---------------------------
# Whisper (opsiyonel)
# ---------------------------
class BasitWhisper:
    def __init__(self):
        self.model = None
        self.model_size = "small"
    
    def _transcribe_without_ffmpeg(self, file_path: str, language: str = "tr"):
        if not SOUND_FILE_AVAILABLE:
            st.error("FFmpeg yok ve 'soundfile' yüklü değil.")
            return None

        try:
            audio_array, sample_rate = sf.read(file_path, dtype='float32', always_2d=True)
            if audio_array.shape[1] > 1:
                audio_array = np.mean(audio_array, axis=1)
            else:
                audio_array = audio_array[:, 0]

            target_sr = 16000
            if sample_rate != target_sr:
                original_length = audio_array.shape[0]
                new_length = int(original_length * (target_sr / float(sample_rate)))
                if original_length > 1 and new_length > 0:
                    audio_array = np.interp(
                        np.linspace(0.0, 1.0, num=new_length, endpoint=False),
                        np.linspace(0.0, 1.0, num=original_length, endpoint=False),
                        audio_array
                    ).astype(np.float32)

            import whisper as _w
            audio_array = _w.pad_or_trim(audio_array)
            mel = _w.log_mel_spectrogram(audio_array).to(self.model.device)
            options = _w.DecodingOptions(language=language, fp16=False)
            result = _w.decode(self.model, mel, options)
            return result.text.strip()

        except Exception as e:
            st.error(f"FFmpeg'siz transkripsiyon hatası: {e}")
            return None

    def model_yukle(self, model_size="small"):
        try:
            with st.spinner(f"Whisper {model_size} yükleniyor..."):
                self.model = whisper.load_model(model_size, device="cpu")
                self.model_size = model_size
                st.success(f"Whisper {model_size} yüklendi")
                return True
        except Exception as e:
            st.error(f"Whisper yükleme hatası: {e}")
            return False
    
    def ses_yaziya_cevir(self, ses_verisi):
        if not self.model:
            st.error("Whisper modeli yüklü değil!")
            return None
        if not ses_verisi:
            st.error("Ses verisi bulunamadı!")
            return None
        
        temp_path = None
        try:
            if isinstance(ses_verisi, bytes):
                audio_data = ses_verisi
            else:
                st.error("Geçersiz ses verisi formatı!")
                return None

            # Bellek içi (FFmpeg'siz) yol
            if SOUND_FILE_AVAILABLE:
                try:
                    st.info("Bellek içi ses işleme deneniyor...")
                    bio = io.BytesIO(audio_data)
                    with sf.SoundFile(bio) as snd:
                        samples = snd.read(always_2d=True, dtype='float32')
                        sample_rate = snd.samplerate

                    if samples.shape[1] > 1:
                        samples = np.mean(samples, axis=1)
                    else:
                        samples = samples[:, 0]

                    target_sr = 16000
                    if sample_rate != target_sr:
                        original_length = samples.shape[0]
                        new_length = int(original_length * (target_sr / float(sample_rate)))
                        if original_length > 1 and new_length > 0:
                            samples = np.interp(
                                np.linspace(0.0, 1.0, num=new_length, endpoint=False),
                                np.linspace(0.0, 1.0, num=original_length, endpoint=False),
                                samples
                            ).astype(np.float32)

                    import whisper as _w
                    samples = _w.pad_or_trim(samples)
                    mel = _w.log_mel_spectrogram(samples).to(self.model.device)
                    options = _w.DecodingOptions(language="tr", fp16=False)
                    decoded = _w.decode(self.model, mel, options)
                    text = decoded.text.strip()
                    if text:
                        st.success(f"Transkripsiyon başarılı (bellek içi)")
                        return text
                    else:
                        st.warning("Konuşma tespit edilemedi, dosya tabanlı yola geçiliyor...")
                except Exception as mem_e:
                    st.warning(f"Bellek içi işleme başarısız: {mem_e}")

            # Dosya tabanlı (FFmpeg)
            try:
                temp_fd, temp_path = tempfile.mkstemp(suffix=".wav", prefix="whisper_")
                os.close(temp_fd)
                with open(temp_path, 'wb') as f:
                    f.write(audio_data)
            except Exception as temp_error:
                st.warning(f"Temp klasörü sorunu: {temp_error}")
                temp_filename = f"temp_audio_{uuid.uuid4().hex[:8]}.wav"
                temp_path = os.path.join(os.getcwd(), temp_filename)
                with open(temp_path, 'wb') as f:
                    f.write(audio_data)
                if not os.path.exists(temp_path) or os.path.getsize(temp_path) == 0:
                    st.error(f"Ses dosyası oluşturulamadı: {temp_path}")
                    return None

            with st.spinner("Ses yazıya çevriliyor..."):
                normalized_path = os.path.normpath(temp_path)
                ffmpeg_exists = shutil.which("ffmpeg") is not None
                if not ffmpeg_exists:
                    st.warning("FFmpeg bulunamadı. Alternatif yöntem kullanılacak.")
                    result_text = self._transcribe_without_ffmpeg(normalized_path, language="tr")
                    return result_text

                try:
                    result = self.model.transcribe(
                        normalized_path, language="tr", fp16=False, verbose=False
                    )
                except Exception as e:
                    st.error(f"Whisper transkripsiyon hatası: {e}")
                    return None

            if result and "text" in result:
                text = result["text"].strip()
                if text:
                    st.success("Transkripsiyon başarılı")
                    return text
                st.warning("Konuşma tespit edilemedi")
                return None
            else:
                st.error("Transkripsiyon sonucu alınamadı")
                return None

        except Exception as e:
            st.error(f"Transkript hatası: {e}")
            return None
        finally:
            if temp_path and os.path.exists(temp_path):
                try:
                    os.remove(temp_path)
                except Exception:
                    pass


# ---------------------------
# gTTS (Text-to-Speech) Yardımcıları
# ---------------------------
def synthesize_tts_tr(text: str, slow: bool = False):
    """Türkçe metni gTTS ile MP3 byte'larına çevirir."""
    if not text:
        return None
    if not GTTS_AVAILABLE:
        st.error("gTTS yüklü değil. Kurulum: pip install gTTS")
        return None
    try:
        tts = gTTS(text=text, lang="tr", slow=slow)
        buffer = io.BytesIO()
        tts.write_to_fp(buffer)
        buffer.seek(0)
        return buffer.read()
    except Exception as e:
        st.error(f"TTS üretimi başarısız: {e}")
        return None


# ---------------------------
# Metin Temizleme Yardımcıları
# ---------------------------
def remove_think_blocks(text: str) -> str:
    if not text:
        return text
    # <think> ... </think> bloklarını kaldır
    try:
        return re.sub(r"<\s*think\s*>[\s\S]*?<\s*/\s*think\s*>", "", text, flags=re.IGNORECASE)
    except Exception:
        return text

def strip_markdown(text: str) -> str:
    if not text:
        return text
    t = text
    # Kod blokları
    t = re.sub(r"```[\s\S]*?```", " ", t)
    # Inline code
    t = re.sub(r"`([^`]*)`", r"\1", t)
    # Bold/italic
    t = re.sub(r"\*\*([^*]+)\*\*", r"\1", t)
    t = re.sub(r"__([^_]+)__", r"\1", t)
    t = re.sub(r"\*([^*]+)\*", r"\1", t)
    t = re.sub(r"_([^_]+)_", r"\1", t)
    # Başlık işaretleri
    t = re.sub(r"^\s*#+\s*", "", t, flags=re.MULTILINE)
    # Linkler: [metin](url) -> metin
    t = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", t)  # resimleri kaldır
    t = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", t)
    # HTML etiketleri
    t = re.sub(r"<[^>]+>", " ", t)
    # Fazla boşlukları sadeleştir
    t = re.sub(r"\s+", " ", t).strip()
    return t

def remove_emojis(text: str) -> str:
    if not text:
        return text
    try:
        emoji_pattern = re.compile(
            "[\U0001F600-\U0001F64F]"  # emoticons
            "|[\U0001F300-\U0001F5FF]"  # symbols & pictographs
            "|[\U0001F680-\U0001F6FF]"  # transport & map symbols
            "|[\U0001F1E0-\U0001F1FF]"  # flags
            "|[\U00002700-\U000027BF]"  # dingbats
            "|[\U0001F900-\U0001F9FF]"  # supplemental symbols
            "|[\U00002600-\U000026FF]"  # misc symbols
            , flags=re.UNICODE
        )
        return emoji_pattern.sub("", text)
    except Exception:
        return text

def sanitize_for_display(text: str) -> str:
    # <think> bloklarını kaldır, diğer formatlama kalsın
    t = remove_think_blocks(text or "")
    return t.strip()

def sanitize_for_tts(text: str) -> str:
    # <think> bloklarını kaldır, markdown ve emojileri temizle
    t = remove_think_blocks(text or "")
    t = strip_markdown(t)
    t = remove_emojis(t)
    return t


# ---------------------------
# Kargo No Normalizasyonu
# ---------------------------
def normalize_kargo_no_value(value: str | None) -> str | None:
    """Kargo numarasındaki nokta, virgül, kısa çizgi ve boşlukları temizler.
    - Eğer alfanümerik ise yalnızca ayırıcıları kaldırır (harfler korunur)
    - Eğer sadece rakamsal ise rakam dışı her şeyi siler
    """
    if not value:
        return value
    if re.search(r"[A-Za-z]", value):
        return re.sub(r"[\s\.,-]+", "", value)
    return re.sub(r"\D+", "", value)

def normalize_tracking_numbers_in_text(text: str) -> str:
    """Metin içindeki uzun rakamsal dizileri (8+ rakam) ayırıcılardan arındırır.
    Örn: 12.345.678 -> 12345678, 1-234-567-890 -> 1234567890
    Harf içeren kombinasyonları olduğu gibi bırakır (sadece ayırıcıları temizler).
    """
    if not text:
        return text

    def _replacer(match: re.Match) -> str:
        candidate = match.group(0)
        # Harf içeriyorsa sadece ayırıcıları temizle
        if re.search(r"[A-Za-z]", candidate):
            cleaned = re.sub(r"[\s\.,-]+", "", candidate)
        else:
            cleaned = re.sub(r"\D+", "", candidate)
        return cleaned if len(re.sub(r"\D", "", cleaned)) >= 8 else candidate

    # Harf içermeyen ama ayırıcılar barındıran uzun sayısal diziler
    pattern = re.compile(r"(?<!\w)(?:[\dA-Za-z][\dA-Za-z\s\.,-]{6,}[\dA-Za-z])(?!\w)")
    return pattern.sub(_replacer, text)


# ---------------------------
# Streamlit Uygulaması
# ---------------------------
def main():
    st.set_page_config(page_title="Jedai Customer Service Chatbot", page_icon="🤖", layout="wide")
    
    st.title("Jedai Customer Service Chatbot")
    st.markdown("**Jedai Customer Service Model 2** ile müşteri hizmetleri desteği")

    # Veritabanı tablolarını oluştur
    if create_tables():
        st.sidebar.success("Veritabanı hazır")
    else:
        st.sidebar.error("Veritabanı bağlantı sorunu")

    # State
    if "messages" not in st.session_state:
        st.session_state.messages = []
    if "ollama_client" not in st.session_state:
        st.session_state.ollama_client = OllamaClient()

    target_model = "hf.co/ulasdesouza/jedai-customer-service-model-2:Q4_K_M"

    # ---------------- Sidebar ---------------- 
    with st.sidebar:
        st.header("Model Ayarları")
        ollama = st.session_state.ollama_client

        if ollama.check_connection():
            st.success("Ollama servisi çalışıyor")
            models = ollama.get_models()
            if target_model in models:
                st.success(f"Model hazır: {target_model}")
                st.session_state.model_ready = True
            else:
                st.error("Model yüklü değil!")
                st.info("Terminalde şu komutla yükleyin:")
                st.code(f"ollama pull {target_model}")
                st.session_state.model_ready = False
        else:
            st.error("Ollama servisi çalışmıyor!")
            st.info("Başlatmak için:")
            st.code("ollama serve")
            st.session_state.model_ready = False

        st.markdown("---")

        # Function Calling Test
        st.header("Function Calling Test")
        
        try:
            conn = get_mysql_connection()
            st.success("MySQL bağlantısı başarılı")
            conn.close()
            st.session_state.db_ready = True
        except Exception as e:
            st.error(f"MySQL bağlantı hatası: {e}")
            st.session_state.db_ready = False

        st.markdown("---")

        # Whisper Ayarları
        st.header("Ses Tanıma")
        if not WHISPER_AVAILABLE:
            st.error("Whisper yüklü değil!")
            st.code("pip install openai-whisper")
        elif not AUDIO_RECORDER_AVAILABLE:
            st.error("Ses kayıt kütüphanesi yüklü değil!")
            st.code("pip install audio-recorder-streamlit")
        else:
            st.success("Ses tanıma hazır")
            whisper_model_size = st.selectbox("Whisper Model:", ["tiny", "base", "small", "medium", "large"], index=2)
            if st.button("Whisper Yükle"):
                if "whisper" not in st.session_state:
                    st.session_state.whisper = BasitWhisper()
                if st.session_state.whisper.model_yukle(whisper_model_size):
                    st.session_state.whisper_yuklu = True
            if st.session_state.get('whisper_yuklu'):
                st.success("Whisper hazır")
            else:
                st.warning("Whisper yüklü değil")

        st.markdown("---")

        # gTTS Ayarları (Text-to-Speech)
        st.header("Sesli Yanıtlar (gTTS)")
        if not GTTS_AVAILABLE:
            st.error("gTTS yüklü değil!")
            st.code("pip install gTTS")
            st.info("gTTS internet bağlantısı gerektirir.")
        else:
            st.success("gTTS hazır")
            if "tts_enabled" not in st.session_state:
                st.session_state.tts_enabled = False
            if "tts_slow" not in st.session_state:
                st.session_state.tts_slow = False

            st.session_state.tts_enabled = st.checkbox(
                "Asistan yanıtlarını seslendir",
                value=st.session_state.tts_enabled,
                help="Asistanın yazılı yanıtlarını Türkçe ses olarak çal"
            )
            st.session_state.tts_slow = st.checkbox(
                "Yavaş okuma",
                value=st.session_state.tts_slow,
                help="Daha anlaşılır ama yavaş okuma"
            )

        st.markdown("---")

        # Düşünme Modu (\no_think)
        st.header("Düşünme Modu")
        if "no_think_enabled" not in st.session_state:
            st.session_state.no_think_enabled = False
        st.session_state.no_think_enabled = st.checkbox(
            "Düşünme (\\no_think ekle)",
            value=st.session_state.no_think_enabled,
            help="Aktifken modele giden her kullanıcı mesajının başına \\no_think eklenir"
        )

        if st.button("Sohbeti Temizle"):
            st.session_state.messages = []
            st.rerun()

        with st.expander("Model Bilgileri"):
            st.markdown("""
**Jedai Customer Service Model 2**

- Türkçe müşteri hizmetleri için optimize
- Sipariş, kargo, iade ve teknik destek akışları
- Anlayışlı ve kibar üslup
- Function calling ile veritabanı entegrasyonu
            """)

    # ---------------- Ana Alan ----------------
    if not st.session_state.get("model_ready", False):
        st.warning("Model hazır değil. Lütfen önce modeli yükleyin.")
        return

    # Chat geçmişi
    for idx, message in enumerate(st.session_state.messages):
        with st.chat_message(message["role"]):
            cleaned_display = sanitize_for_display(message.get("content", ""))
            st.markdown(cleaned_display)
            # Asistan mesajlarını isteğe bağlı seslendir
            if message.get("role") == "assistant" and GTTS_AVAILABLE:
                if st.session_state.get("tts_enabled"):
                    audio_bytes = message.get("audio_mp3")
                    if not audio_bytes:
                        audio_bytes = synthesize_tts_tr(
                            sanitize_for_tts(message.get("content", "")),
                            slow=st.session_state.get("tts_slow", False)
                        )
                        if audio_bytes:
                            message["audio_mp3"] = audio_bytes
                    if audio_bytes:
                        st.audio(audio_bytes, format="audio/mp3")
                else:
                    if st.button("Yanıtı seslendir", key=f"tts_{idx}"):
                        audio_bytes = synthesize_tts_tr(
                            sanitize_for_tts(message.get("content", "")),
                            slow=st.session_state.get("tts_slow", False)
                        )
                        if audio_bytes:
                            message["audio_mp3"] = audio_bytes
                            st.audio(audio_bytes, format="audio/mp3")

    # Sesle soru → yazı → cevap
    if WHISPER_AVAILABLE and AUDIO_RECORDER_AVAILABLE and st.session_state.get("whisper_yuklu"):
        st.markdown("### Ses ile Soru Sor")
        ses_verisi = audio_recorder(text="Kayıt", recording_color="#e74c3c", neutral_color="#34495e", icon_name="microphone")
        if ses_verisi:
            try:
                if isinstance(ses_verisi, bytes) and len(ses_verisi) > 0:
                    st.audio(ses_verisi, format="audio/wav")
                    if st.button("Ses → Yazı → Gönder"):
                        with st.spinner("Ses işleniyor..."):
                            yazi = st.session_state.whisper.ses_yaziya_cevir(ses_verisi)

                        if yazi and yazi.strip():
                            st.session_state.messages.append({"role": "user", "content": yazi})
                            with st.chat_message("user"):
                                st.markdown(yazi)

                            with st.chat_message("assistant"):
                                with st.spinner("Yanıt hazırlanıyor..."):
                                    # Düşünme modu: modele giden prompt'u dönüştür
                                    yazi_for_model = normalize_tracking_numbers_in_text(yazi)
                                    if st.session_state.get("no_think_enabled"):
                                        yazi_for_model = "\\no_think " + yazi_for_model

                                    if st.session_state.get('db_ready'):
                                        response = ollama.process_query_with_functions(yazi_for_model, target_model)
                                    else:
                                        system_prompt = (
                                            "Sen profesyonel bir müşteri hizmetleri temsilcisisin. "
                                            "Nazik, sabırlı ve çözüm odaklı yanıt ver."
                                        )
                                        response = ollama.generate_response(target_model, yazi_for_model, system_prompt)

                                    st.markdown(sanitize_for_display(response))
                                    # TTS: Asistan cevabını seslendir (isteğe bağlı)
                                    audio_bytes = None
                                    if GTTS_AVAILABLE and st.session_state.get("tts_enabled"):
                                        audio_bytes = synthesize_tts_tr(
                                            sanitize_for_tts(response),
                                            slow=st.session_state.get("tts_slow", False)
                                        )
                                        if audio_bytes:
                                            st.audio(audio_bytes, format="audio/mp3")

                            asistan_mesaji = {"role": "assistant", "content": response}
                            if 'audio_bytes' in locals() and audio_bytes:
                                asistan_mesaji["audio_mp3"] = audio_bytes
                            st.session_state.messages.append(asistan_mesaji)
                        else:
                            st.warning("Ses yazıya çevrilemedi veya konuşma tespit edilemedi")
            except Exception as e:
                st.error(f"Ses işleme hatası: {e}")

    # Metin girişi
    if prompt := st.chat_input("Merhaba! Size nasıl yardımcı olabilirim?"):
        st.session_state.messages.append({"role": "user", "content": prompt})
        with st.chat_message("user"):
            st.markdown(prompt)

        with st.chat_message("assistant"):
            with st.spinner("Yanıt hazırlanıyor..."):
                # Düşünme modu: modele giden prompt'u dönüştür
                prompt_for_model = normalize_tracking_numbers_in_text(prompt)
                if st.session_state.get("no_think_enabled"):
                    prompt_for_model = "\\no_think " + prompt_for_model

                if st.session_state.get('db_ready'):
                    response = ollama.process_query_with_functions(prompt_for_model, target_model)
                else:
                    system_prompt = (
                        "Sen profesyonel bir müşteri hizmetleri temsilcisisin. "
                        "Nazik, sabırlı ve çözüm odaklı yanıt ver."
                    )
                    response = ollama.generate_response(target_model, prompt_for_model, system_prompt)

                st.markdown(sanitize_for_display(response))
                # TTS: Asistan cevabını seslendir (isteğe bağlı)
                audio_bytes = None
                if GTTS_AVAILABLE and st.session_state.get("tts_enabled"):
                    audio_bytes = synthesize_tts_tr(
                        sanitize_for_tts(response),
                        slow=st.session_state.get("tts_slow", False)
                    )
                    if audio_bytes:
                        st.audio(audio_bytes, format="audio/mp3")

        asistan_mesaji = {"role": "assistant", "content": response}
        if 'audio_bytes' in locals() and audio_bytes:
            asistan_mesaji["audio_mp3"] = audio_bytes
        st.session_state.messages.append(asistan_mesaji)


if __name__ == "__main__":
    main()