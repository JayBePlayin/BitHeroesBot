Source code of two libraries shipped with Tesseract OCR (resources/ocr)

Most of Tesseract's libraries are under permissive licenses (see THIRD_PARTY_LICENSES.txt). These two are under GNU
licenses that ask for their source code to travel with them, so it is here, unchanged, as published by their authors:

- libiconv-1.17.tar.gz (+ its GNU signature .sig)
  GNU libiconv 1.17, LGPL-2.1-or-later. Built into resources/ocr/libiconv-2.dll.
  From https://ftp.gnu.org/pub/gnu/libiconv/
  SHA-256 8f74213b56238c85a50a5329f77e06198771e70dd9a739779f4c02f65d971313

- jbigkit-2.1.tar.gz
  JBIG-KIT 2.1, GPL-2.0-or-later. Built into resources/ocr/libjbig-0.dll.
  From https://www.cl.cam.ac.uk/~mgk25/jbigkit/
  SHA-256 de7106b6bfaf495d6865c7dd7ac6ca1381bd12e0d81405ea81e7f2167263d932

How the DLLs were built: the Tesseract 5.4.0.20240606 Windows build by UB Mannheim uses the MSYS2 MinGW-w64 packages
of these libraries (mingw-w64-x86_64-libiconv and mingw-w64-x86_64-jbigkit). Their build scripts and the small patches
MSYS2 applies are published at https://github.com/msys2/MINGW-packages (folders mingw-w64-libiconv and
mingw-w64-jbigkit).

The bot never links to these libraries: only tesseract.exe, a separate program the bot starts to read text, loads
them. Any compatible build of the two DLLs can replace the ones in resources/ocr (or in an "ocr" folder placed next to
BitHeroesBot.exe, which the bot uses instead of its own copy).
