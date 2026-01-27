# PDF Image Remover

This Python script removes all images from a PDF file and creates a clean version without any images.

## Requirements

You'll need to install PyMuPDF (also known as fitz) before running the script:

```bash
pip install PyMuPDF
```

## Usage

### Basic usage (auto-generates output filename):
```bash
python remove_images_from_pdf.py input.pdf
```

This will create a file named `input_no_images.pdf`

### Specify custom output filename:
```bash
python remove_images_from_pdf.py input.pdf output.pdf
```

## How it works

1. Opens the input PDF file
2. Iterates through each page
3. Detects all images on each page
4. Removes the images using their xref (cross-reference)
5. Saves the cleaned PDF to the output file
6. Shows a summary of how many images were removed

## Example Output

```
Processing PDF: document.pdf
Total pages: 5
Page 1: Found 2 image(s)
Page 3: Found 1 image(s)
Page 5: Found 3 image(s)

✓ Success!
  Total images removed: 6
  Output saved to: document_no_images.pdf
```

## Notes

- The script preserves all text, formatting, and layout
- Only images are removed
- The output PDF is optimized (garbage collection, deflate compression)
- If a page has no images, it remains unchanged