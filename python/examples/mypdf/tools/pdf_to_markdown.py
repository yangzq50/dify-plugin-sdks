from collections.abc import Generator
from typing import Any
import requests
import io
import pypdfium2

from dify_plugin import Tool
from dify_plugin.entities.tool import ToolInvokeMessage
from dify_plugin.file.file import File

class PdfToMarkdownTool(Tool):
    def _invoke(self, tool_parameters: dict[str, Any]) -> Generator[ToolInvokeMessage, None, None]:
        file_param = tool_parameters.get("file")
        if not file_param or not isinstance(file_param, File):
            yield self.create_text_message("No valid file provided.")
            return

        try:
             pdf_bytes = file_param.blob
        except Exception as e:
             yield self.create_text_message(f"Failed to download file: {e}")
             return
             
        filename = file_param.filename or "document.pdf"
        
        # 1. Extract Text
        try:
            text_content = self._extract_text(pdf_bytes)
        except Exception as e:
            text_content = f"Error extracting text: {e}"

        # 2. Extract Images (Primary: ConvertAPI, Backup: pypdfium2 page rendering)
        images = [] # List of (bytes, ext)
        secret = self.runtime.credentials.get("convertapi_secret")
        
        convertapi_success = False
        if secret:
            try:
                images = self._extract_images_convertapi(secret, pdf_bytes, filename)
                convertapi_success = True
            except Exception as e:
                 print(f"ConvertAPI failed: {e}. Falling back to local processing.")
        
        if not convertapi_success:
            try:
                images = self._extract_images_local(pdf_bytes)
            except Exception as e:
                print(f"Local extraction failed: {e}")
            
        # 3. Upload Images and append to Markdown
        image_mds = []
        for i, (img_data, ext) in enumerate(images):
             mime = "image/png"
             if ext.lower() in ['jpg', 'jpeg']: mime = "image/jpeg"
             elif ext.lower() == 'png': mime = "image/png"
             
             try:
                 upload_resp = self.session.file.upload(f"image_{i+1}.{ext}", img_data, mime)
                 # Use preview_url if available, else standard placeholder
                 url = getattr(upload_resp, 'preview_url', None)
                 
                 # Note: in some Dify environments, upload_resp might be a dict or object. 
                 # The SDK defines it as UploadFileResponse object.
                 if not url and hasattr(upload_resp, 'id'):
                     # If no URL, we can't display it easily in standard markdown without a specific Dify syntax
                     # But we'll try to provide a hint.
                     image_mds.append(f"![Image {i+1}](uploaded_id:{upload_resp.id})")
                 else:
                     image_mds.append(f"![Image {i+1}]({url})")
             except Exception as e:
                 image_mds.append(f"\n[Failed to upload image {i+1}: {e}]")
        
        final_markdown = text_content + "\n\n" + "\n".join(image_mds)
        yield self.create_text_message(final_markdown)

    def _extract_text(self, pdf_bytes: bytes) -> str:
        pdf = pypdfium2.PdfDocument(pdf_bytes)
        text_list = []
        try:
            for page in pdf:
                text_page = page.get_textpage()
                text_list.append(text_page.get_text_range())
                text_page.close()
                page.close()
        finally:
            pdf.close()
        return "\n\n".join(text_list)

    def _extract_images_convertapi(self, secret: str, pdf_bytes: bytes, filename: str) -> list[tuple[bytes, str]]:
        url = f"https://v2.convertapi.com/convert/pdf/to/extract-images?Secret={secret}"
        response = requests.post(url, files={'File': (filename, pdf_bytes)}, timeout=60)
        response.raise_for_status()
        data = response.json()
        
        images = []
        if 'Files' in data:
            for f in data['Files']:
                file_url = f.get('Url')
                file_ext = f.get('FileExt', 'png')
                if file_url:
                    img_resp = requests.get(file_url, timeout=60)
                    images.append((img_resp.content, file_ext))
        return images

    def _extract_images_local(self, pdf_bytes: bytes) -> list[tuple[bytes, str]]:
        # Render pages as images for backup
        images = []
        pdf = pypdfium2.PdfDocument(pdf_bytes)
        try:
            for page in pdf:
                 # Render to bitmap (scale 2 for better quality)
                 bitmap = page.render(scale=2)
                 pil_image = bitmap.to_pil()
                 
                 # Save to bytes
                 img_byte_arr = io.BytesIO()
                 pil_image.save(img_byte_arr, format='PNG')
                 images.append((img_byte_arr.getvalue(), 'png'))
                 
                 page.close()
        finally:
            pdf.close()
        return images
