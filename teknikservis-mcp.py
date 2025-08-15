import os
import json
import logging
import mysql.connector
from fastmcp import FastMCP

# Logging ayarları
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("mysql-mcp")

# Ortam değişkenleri
MYSQL_HOST = os.getenv("MYSQL_HOST", "localhost")
MYSQL_USER = os.getenv("MYSQL_USER", "root")
MYSQL_PASSWORD = os.getenv("MYSQL_PASSWORD", "halil200118.")
MYSQL_DATABASE = os.getenv("MYSQL_DATABASE", "teknofest")
API_KEY = os.getenv("MCP_API_KEY", "dev-key")

# MySQL bağlantısı
def get_mysql_connection():
    return mysql.connector.connect(
        host=MYSQL_HOST,
        user=MYSQL_USER,
        password=MYSQL_PASSWORD,
        database=MYSQL_DATABASE
    )

# Tabloları oluştur
def create_tables():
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
        logger.info("Tablolar başarıyla oluşturuldu")
        
    except Exception as e:
        logger.error(f"Tablo oluşturma hatası: {e}")
    finally:
        cursor.close()
        conn.close()

# MCP sunucusu
mcp = FastMCP("MySQL MCP")

@mcp.tool()
def kargom_nerede(kargo_no: str = None, telefon: str = None, islem: str = "sorgula", iptal_nedeni: str = None) -> str:
    """
    Kargo takip sistemi. Kargo durumunu sorgula veya iptal et.
    
    Parametreler:
    - kargo_no: Kargo takip numarası
    - telefon: Alıcının telefon numarası (alternatif sorgulama)
    - islem: 'sorgula' veya 'iptal' (varsayılan: sorgula)
    - iptal_nedeni: İptal ediliyorsa neden
    """
    try:
        conn = get_mysql_connection()
        cursor = conn.cursor(dictionary=True)
        
        if islem == "iptal":
            if not kargo_no:
                return "Kargo iptal etmek için kargo numarası gerekli"
            
            # Kargo durumunu iptal yap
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
        return f"Hata: {str(e)}"
    finally:
        cursor.close()
        conn.close()

@mcp.tool()
def teknik_servis_takip(takip_no: str = None, telefon: str = None, islem: str = "sorgula", 
                       musteri_adi: str = None, urun_adi: str = None, urun_modeli: str = None, 
                       ariza_tanimi: str = None, tahmini_sure: str = None) -> str:
    """
    Teknik servis takip sistemi. Servis durumunu sorgula veya yeni servis talebi oluştur.
    
    Parametreler:
    - takip_no: Servis takip numarası
    - telefon: Müşteri telefonu
    - islem: 'sorgula' veya 'yeni_talep' (varsayılan: sorgula)
    - musteri_adi: Müşteri adı (yeni talep için)
    - urun_adi: Ürün adı (yeni talep için)
    - urun_modeli: Ürün modeli (yeni talep için)
    - ariza_tanimi: Arıza tanımı (yeni talep için)
    - tahmini_sure: Tahmini süre (yeni talep için)
    """
    try:
        conn = get_mysql_connection()
        cursor = conn.cursor(dictionary=True)
        
        if islem == "yeni_talep":
            if not all([musteri_adi, telefon, urun_adi, ariza_tanimi]):
                return "Yeni talep için müşteri adı, telefon, ürün adı ve arıza tanımı gerekli"
            
            # Yeni takip numarası oluştur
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
        return f"Hata: {str(e)}"
    finally:
        cursor.close()
        conn.close()

if __name__ == "__main__":
    # Tabloları oluştur
    create_tables()
    
    # MySQL bağlantısını test et
    try:
        conn = get_mysql_connection()
        logger.info("✅ MySQL bağlantısı başarılı")
        conn.close()
    except Exception as e:
        logger.error("❌ MySQL bağlantı hatası: %s", e)
    
    # Sunucuyu başlat
    logger.info("🚀 MCP sunucusu port 8000'de başlatılıyor...")
    
    # Token varsa güvenlikli başlat
    bearer_token = os.getenv("MCP_TOKEN")
    if bearer_token:
        logger.info("🔒 Bearer token ile güvenlikli başlatılıyor...")
        mcp.run(transport="streamable-http", host="0.0.0.0", port=8000, bearer_token=bearer_token)
    else:
        logger.info("⚠️ Token yok - güvenliksiz başlatılıyor...")
        mcp.run()
