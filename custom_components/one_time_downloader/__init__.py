"""
Custom component for Home Assistant to provide a one-time download link for files.
Files are served from the /config/www directory and deleted after download.
"""
import logging
import os
from aiohttp import web
import asyncio

from homeassistant.core import HomeAssistant
from homeassistant.components import http
from homeassistant.config import ConfigType

# Definice domény naší integrace
DOMAIN = "one_time_downloader"
_LOGGER = logging.getLogger(__name__)

async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Nastaví webový endpoint pro jednorázové stahování."""

    _LOGGER.info("Registruji endpoint /api/download/{filename}")

    # Zaregistrujeme novou "view" (kontroler), která bude obsluhovat naši URL
    hass.http.register_view(OneTimeDownloadView(hass))

    # Vrátíme True, pokud vše proběhlo v pořádku
    return True


class OneTimeDownloadView(http.HomeAssistantView):
    """Třída pro obsluhu jednorázového stažení souboru."""

    url = "/api/download/{filename}"
    name = "api:one_time_download"
    requires_auth = False # Nastavte na True, pokud má být stahování jen pro přihlášené uživatele

    def __init__(self, hass: HomeAssistant):
        """Inicializace."""
        self.hass = hass

    async def get(self, request: web.Request, filename: str) -> web.StreamResponse:
        """Metoda pro obsluhu GET požadavku (když někdo otevře URL)."""
        
        www_dir = self.hass.config.path("www")
        file_path = os.path.normpath(os.path.join(www_dir, filename))

        if not file_path.startswith(www_dir):
            _LOGGER.warning("Pokus o přístup k souboru mimo adresář www: %s", filename)
            raise web.HTTPForbidden()

        if not os.path.exists(file_path) or not os.path.isfile(file_path):
            _LOGGER.warning("Požadovaný soubor pro stažení neexistuje: %s", file_path)
            raise web.HTTPNotFound()

        _LOGGER.info("Poskytuji soubor ke stažení (streaming): %s", file_path)

        try:
            # Připravíme streaming odpověď s hlavičkami pro vynucení stažení
            response = web.StreamResponse(
                headers={'Content-Disposition': f'attachment; filename="{filename}"'}
            )
            # Nastavíme velikost souboru pro správné zobrazení průběhu stahování
            response.content_length = os.path.getsize(file_path)
            # Volitelně můžeme nastavit i typ obsahu, pokud ho známe
            # response.content_type = 'application/octet-stream'
            
            await response.prepare(request)

            # Otevřeme soubor a postupně ho zapisujeme do odpovědi
            # Používáme hass.async_add_executor_job, aby I/O operace neblokovaly Home Assistant
            def read_file_sync(path):
                with open(path, 'rb') as f:
                    return f.read()

            file_content = await self.hass.async_add_executor_job(read_file_sync, file_path)
            await response.write(file_content)
            
            # Počkáme, dokud se data skutečně neodešlou
            await response.drain()

            return response

        finally:
            # Tento blok se nyní spustí až po kompletním odeslání odpovědi
            _LOGGER.info("Mažu soubor po odeslání: %s", file_path)
            try:
                # Spustíme mazání souboru, které už neovlivní odeslaná data
                await self.hass.async_add_executor_job(os.remove, file_path)
                _LOGGER.info("Soubor %s úspěšně smazán.", file_path)
            except OSError as e:
                _LOGGER.error("Chyba při mazání souboru %s: %s", file_path, e)
