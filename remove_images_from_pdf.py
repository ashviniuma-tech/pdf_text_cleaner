#!/usr/bin/env python3
"""
PDF Image Remover
Removes all images from a PDF file and saves a clean version without images.
"""

import sys
import fitz  # PyMuPDF

def remove_images_from_pdf(input_pdf_path, output_pdf_path):
    """
    Remove all images from a PDF file.
    
    Args:
        input_pdf_path: Path to the input PDF file
        output_pdf_path: Path to save the output PDF file
    """
    try:
        # Open the PDF
        doc = fitz.open(input_pdf_path)
        
        print(f"Processing PDF: {input_pdf_path}")
        print(f"Total pages: {len(doc)}")
        
        total_images_removed = 0
        
        # Iterate through each page
        for page_num in range(len(doc)):
            page = doc[page_num]
            
            # Get all images on the page
            image_list = page.get_images(full=True)
            
            if image_list:
                print(f"Page {page_num + 1}: Found {len(image_list)} image(s)")
                
                # We need to collect all xrefs first before deleting
                xrefs_to_delete = [img[0] for img in image_list]
                
                # Now delete each image by its xref
                for xref in xrefs_to_delete:
                    try:
                        page.delete_image(xref)
                        total_images_removed += 1
                    except Exception as e:
                        print(f"  Warning: Could not delete image with xref {xref}: {e}")
            else:
                print(f"Page {page_num + 1}: No images found")
        
        # Clean and save the modified PDF
        print("\nCleaning and saving PDF...")
        doc.save(output_pdf_path, garbage=4, deflate=True, clean=True)
        doc.close()
        
        print(f"\n✓ Success!")
        print(f"  Total images removed: {total_images_removed}")
        print(f"  Output saved to: {output_pdf_path}")
        
        return True
        
    except Exception as e:
        print(f"Error processing PDF: {str(e)}")
        import traceback
        traceback.print_exc()
        return False

def main():
    """Main function to handle command line arguments."""
    if len(sys.argv) < 2:
        print("Usage: python remove_images_from_pdf.py <input_pdf> [output_pdf]")
        print("\nExample:")
        print("  python remove_images_from_pdf.py input.pdf")
        print("  python remove_images_from_pdf.py input.pdf output_no_images.pdf")
        sys.exit(1)
    
    input_pdf = sys.argv[1]
    
    # If output path not provided, create one based on input filename
    if len(sys.argv) >= 3:
        output_pdf = sys.argv[2]
    else:
        # Create output filename by adding "_no_images" before the extension
        if input_pdf.lower().endswith('.pdf'):
            output_pdf = input_pdf[:-4] + '_no_images.pdf'
        else:
            output_pdf = input_pdf + '_no_images.pdf'
    
    # Process the PDF
    success = remove_images_from_pdf(input_pdf, output_pdf)
    
    if not success:
        sys.exit(1)

if __name__ == "__main__":
    main()