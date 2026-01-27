"""
PDF Processing Pipeline - All-in-One Script
This script contains all 6 steps in a single file.
"""

import fitz  # PyMuPDF
import pdfplumber
import re
from pathlib import Path
import shutil
import sys


# ============================================================================
# STEP 1: PDF Uploader
# ============================================================================
class PDFUploader:
    def __init__(self, upload_dir="uploads"):
        """Initialize the PDF uploader with a directory for uploads."""
        self.upload_dir = Path(upload_dir)
        self.upload_dir.mkdir(exist_ok=True)
        
    def upload_pdf(self, file_path):
        """Upload and validate a PDF file."""
        file_path = Path(file_path)
        
        if not file_path.exists():
            raise FileNotFoundError(f"File not found: {file_path}")
        
        if file_path.suffix.lower() != '.pdf':
            raise ValueError("File must be a PDF")
        
        destination = self.upload_dir / file_path.name
        
        with open(file_path, 'rb') as src:
            with open(destination, 'wb') as dst:
                dst.write(src.read())
        
        print(f"✓ PDF uploaded successfully: {destination}")
        return str(destination)


# ============================================================================
# STEP 2: Image Remover
# ============================================================================
class ImageRemover:
    def remove_images(self, input_pdf, output_pdf):
        """Remove all images from a PDF."""
        input_pdf = Path(input_pdf)
        output_pdf = Path(output_pdf)
        
        if not input_pdf.exists():
            raise FileNotFoundError(f"Input PDF not found: {input_pdf}")
        
        # Ensure output directory exists
        output_pdf.parent.mkdir(parents=True, exist_ok=True)
        
        doc = fitz.open(input_pdf)
        
        for page_num in range(len(doc)):
            page = doc[page_num]
            image_list = page.get_images()
            
            for img in image_list:
                xref = img[0]
                try:
                    page.delete_image(xref)
                except:
                    pass
            
            print(f"✓ Processed page {page_num + 1}/{len(doc)}")
        
        doc.save(output_pdf)
        doc.close()
        
        print(f"✓ Images removed. Output saved to: {output_pdf}")
        return str(output_pdf)


# ============================================================================
# STEP 3: Table and Equation Converter
# ============================================================================
class TableEquationConverter:
    def extract_tables(self, pdf_path):
        """Extract tables from PDF using pdfplumber."""
        tables_data = {}
        
        with pdfplumber.open(pdf_path) as pdf:
            for page_num, page in enumerate(pdf.pages):
                tables = page.extract_tables()
                if tables:
                    tables_data[page_num] = tables
                    print(f"✓ Found {len(tables)} table(s) on page {page_num + 1}")
        
        return tables_data
    
    def table_to_text(self, table):
        """Convert a table to readable text format."""
        if not table:
            return ""
        
        text_lines = []
        for row in table:
            cleaned_row = [str(cell).strip() if cell else "" for cell in row]
            text_lines.append(" | ".join(cleaned_row))
        
        return "\n".join(text_lines)
    
    def extract_equations(self, pdf_path):
        """Extract potential equations from PDF text."""
        equations_data = {}
        doc = fitz.open(pdf_path)
        
        equation_patterns = [
            r'[A-Za-z]+\s*=\s*[^,\.]+',
            r'\$.*?\$',
            r'\\\[.*?\\\]',
            r'\\begin\{equation\}.*?\\end\{equation\}',
        ]
        
        for page_num in range(len(doc)):
            page = doc[page_num]
            text = page.get_text()
            
            equations = []
            for pattern in equation_patterns:
                matches = re.findall(pattern, text, re.DOTALL)
                equations.extend(matches)
            
            if equations:
                equations_data[page_num] = equations
                print(f"✓ Found {len(equations)} potential equation(s) on page {page_num + 1}")
        
        doc.close()
        return equations_data
    
    def convert_and_save(self, input_pdf, output_txt):
        """Extract tables and equations and save to text file."""
        input_pdf = Path(input_pdf)
        output_txt = Path(output_txt)
        
        if not input_pdf.exists():
            raise FileNotFoundError(f"Input PDF not found: {input_pdf}")
        
        # Ensure output directory exists
        output_txt.parent.mkdir(parents=True, exist_ok=True)
        
        print("\n--- Extracting Tables ---")
        tables = self.extract_tables(input_pdf)
        
        print("\n--- Extracting Equations ---")
        equations = self.extract_equations(input_pdf)
        
        with open(output_txt, 'w', encoding='utf-8') as f:
            f.write("=" * 80 + "\n")
            f.write("TABLES AND EQUATIONS EXTRACTED FROM PDF\n")
            f.write("=" * 80 + "\n\n")
            
            if tables:
                f.write("\n--- TABLES ---\n\n")
                for page_num, page_tables in tables.items():
                    f.write(f"\nPage {page_num + 1}:\n")
                    f.write("-" * 40 + "\n")
                    for idx, table in enumerate(page_tables):
                        f.write(f"\nTable {idx + 1}:\n")
                        f.write(self.table_to_text(table))
                        f.write("\n" + "-" * 40 + "\n")
            
            if equations:
                f.write("\n\n--- EQUATIONS ---\n\n")
                for page_num, page_equations in equations.items():
                    f.write(f"\nPage {page_num + 1}:\n")
                    f.write("-" * 40 + "\n")
                    for idx, eq in enumerate(page_equations):
                        f.write(f"Equation {idx + 1}: {eq}\n")
                    f.write("-" * 40 + "\n")
        
        print(f"\n✓ Tables and equations saved to: {output_txt}")
        return str(output_txt)


# ============================================================================
# STEP 4: Content Extractor
# ============================================================================
class ContentExtractor:
    def __init__(self):
        self.section_headers = [
            r'^(Abstract|Introduction|Background|Methods?|Methodology|Results?|Discussion|Conclusion|Literature Review)',
            r'^\d+\.?\s+[A-Z]',
        ]
        
        self.remove_patterns = {
            'urls': r'https?://[^\s]+',
            'emails': r'\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b',
            'example_headers': r'(?i)(example|e\.g\.|for instance)[:\s]',
            'metadata': r'(?i)(doi:|arxiv:|issn:|isbn:)',
        }
    
    def is_section_header(self, line):
        """Check if a line is likely a section header."""
        line = line.strip()
        if not line:
            return False
        
        for pattern in self.section_headers:
            if re.match(pattern, line, re.IGNORECASE):
                return True
        
        if line.isupper() and len(line.split()) > 1 and len(line) < 100:
            return True
        
        return False
    
    def should_remove_line(self, line):
        """Check if a line should be removed."""
        line = line.strip()
        
        if not line:
            return True
        
        for pattern_name, pattern in self.remove_patterns.items():
            if re.search(pattern, line):
                return True
        
        if len(line) < 10 and re.match(r'^[\d\s\-\.]+$', line):
            return True
        
        return False
    
    def is_reference_section_start(self, line):
        """Check if line marks the start of references."""
        line = line.strip().lower()
        reference_keywords = ['references', 'bibliography', 'works cited', 'citations']
        
        for keyword in reference_keywords:
            if line == keyword or line.startswith(keyword):
                return True
        
        return False
    
    def remove_examples(self, text):
        """Remove example sections from text."""
        example_pattern = r'(?i)Example[:\s][^\n]*(?:\n(?!\n)[^\n]*)*'
        text = re.sub(example_pattern, '', text)
        
        eg_pattern = r'(?i)[\(,]\s*e\.g\.[,\s][^\)\.]*[\)\.]'
        text = re.sub(eg_pattern, '.', text)
        
        return text
    
    def extract_sections(self, pdf_path):
        """Extract content section by section from PDF."""
        pdf_path = Path(pdf_path)
        
        if not pdf_path.exists():
            raise FileNotFoundError(f"PDF not found: {pdf_path}")
        
        doc = fitz.open(pdf_path)
        
        all_text = []
        for page in doc:
            all_text.append(page.get_text())
        
        doc.close()
        
        full_text = "\n".join(all_text)
        lines = full_text.split('\n')
        
        sections = {}
        current_section = "Introduction"
        current_content = []
        in_references = False
        
        for line in lines:
            if self.is_reference_section_start(line):
                in_references = True
                print(f"✓ Found references section, stopping extraction")
                break
            
            if in_references:
                continue
            
            if self.is_section_header(line):
                if current_content:
                    sections[current_section] = '\n'.join(current_content)
                
                current_section = line.strip()
                current_content = []
                print(f"✓ Found section: {current_section}")
                continue
            
            if not self.should_remove_line(line):
                current_content.append(line)
        
        if current_content and not in_references:
            sections[current_section] = '\n'.join(current_content)
        
        return sections
    
    def save_extracted_content(self, input_pdf, output_txt):
        """Extract and save meaningful content."""
        input_pdf = Path(input_pdf)
        output_txt = Path(output_txt)
        
        # Ensure output directory exists
        output_txt.parent.mkdir(parents=True, exist_ok=True)
        
        print("\n--- Extracting Sections ---")
        sections = self.extract_sections(input_pdf)
        
        with open(output_txt, 'w', encoding='utf-8') as f:
            f.write("=" * 80 + "\n")
            f.write("EXTRACTED MEANINGFUL CONTENT\n")
            f.write("=" * 80 + "\n\n")
            
            for section_name, content in sections.items():
                content = self.remove_examples(content)
                content = re.sub(r'\n{3,}', '\n\n', content)
                
                f.write(f"\n{'=' * 80}\n")
                f.write(f"SECTION: {section_name}\n")
                f.write(f"{'=' * 80}\n\n")
                f.write(content.strip())
                f.write("\n\n")
        
        print(f"\n✓ Meaningful content extracted and saved to: {output_txt}")
        print(f"✓ Total sections extracted: {len(sections)}")
        return str(output_txt)


# ============================================================================
# STEP 5: Reference Remover
# ============================================================================
class ReferenceRemover:
    def __init__(self):
        self.reference_keywords = [
            'references',
            'bibliography',
            'works cited',
            'citations',
            'reference list',
        ]
    
    def find_reference_page(self, doc):
        """Find the page where references section starts."""
        for page_num in range(len(doc)):
            page = doc[page_num]
            text = page.get_text()
            lines = text.split('\n')
            
            for line in lines[:20]:
                line_lower = line.strip().lower()
                
                for keyword in self.reference_keywords:
                    if line_lower == keyword or line_lower.startswith(keyword):
                        print(f"✓ Found references section on page {page_num + 1}")
                        return page_num
        
        return None
    
    def remove_references(self, input_pdf, output_pdf):
        """Remove references section from PDF."""
        input_pdf = Path(input_pdf)
        output_pdf = Path(output_pdf)
        
        if not input_pdf.exists():
            raise FileNotFoundError(f"Input PDF not found: {input_pdf}")
        
        # Ensure output directory exists
        output_pdf.parent.mkdir(parents=True, exist_ok=True)
        
        doc = fitz.open(input_pdf)
        total_pages = len(doc)  # Get total pages before closing
        
        ref_page = self.find_reference_page(doc)
        
        if ref_page is None:
            print("⚠ No references section found. Saving original document.")
            doc.save(output_pdf)
            doc.close()
            return str(output_pdf)
        
        new_doc = fitz.open()
        
        for page_num in range(ref_page):
            new_doc.insert_pdf(doc, from_page=page_num, to_page=page_num)
            print(f"✓ Copied page {page_num + 1}")
        
        new_doc.save(output_pdf)
        new_doc.close()
        doc.close()
        
        print(f"\n✓ References section removed. Output saved to: {output_pdf}")
        print(f"✓ Removed {total_pages - ref_page} page(s) containing references")
        return str(output_pdf)


# ============================================================================
# STEP 6: PDF Processor
# ============================================================================
class PDFProcessor:
    def __init__(self, output_dir="processed_pdfs"):
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(exist_ok=True)
    
    def process_pdf_complete(self, input_pdf, output_filename=None):
        """Complete PDF processing pipeline."""
        input_pdf = Path(input_pdf)
        
        if not input_pdf.exists():
            raise FileNotFoundError(f"Input PDF not found: {input_pdf}")
        
        if output_filename is None:
            output_filename = f"processed_{input_pdf.name}"
        
        final_output = self.output_dir / output_filename
        
        print("\n" + "=" * 80)
        print("PROCESSING PDF - COMPLETE PIPELINE")
        print("=" * 80 + "\n")
        
        print("Step 1: Removing images...")
        temp_no_images = self.output_dir / "temp_no_images.pdf"
        self._remove_images(input_pdf, temp_no_images)
        
        print("\nStep 2: Removing references section...")
        self._remove_references(temp_no_images, final_output)
        
        if temp_no_images.exists():
            temp_no_images.unlink()
        
        print("\n" + "=" * 80)
        print("✓ PROCESSING COMPLETE!")
        print("=" * 80)
        print(f"\nFinal processed PDF: {final_output}")
        print(f"File size: {final_output.stat().st_size / 1024:.2f} KB")
        
        return str(final_output)
    
    def _remove_images(self, input_pdf, output_pdf):
        """Remove images from PDF."""
        doc = fitz.open(input_pdf)
        
        for page_num in range(len(doc)):
            page = doc[page_num]
            image_list = page.get_images()
            
            for img in image_list:
                xref = img[0]
                try:
                    page.delete_image(xref)
                except:
                    pass
        
        doc.save(output_pdf)
        doc.close()
        print(f"   ✓ Images removed")
    
    def _remove_references(self, input_pdf, output_pdf):
        """Remove references section."""
        doc = fitz.open(input_pdf)
        total_pages = len(doc)  # Get total pages before closing
        
        ref_page = None
        reference_keywords = ['references', 'bibliography', 'works cited']
        
        for page_num in range(total_pages):
            page = doc[page_num]
            text = page.get_text()
            lines = text.split('\n')
            
            for line in lines[:20]:
                line_lower = line.strip().lower()
                for keyword in reference_keywords:
                    if line_lower == keyword or line_lower.startswith(keyword):
                        ref_page = page_num
                        break
                if ref_page is not None:
                    break
            if ref_page is not None:
                break
        
        if ref_page is None:
            doc.save(output_pdf)
            doc.close()
            print(f"   ⚠ No references section found")
            return
        
        new_doc = fitz.open()
        for page_num in range(ref_page):
            new_doc.insert_pdf(doc, from_page=page_num, to_page=page_num)
        
        new_doc.save(output_pdf)
        new_doc.close()
        doc.close()
        print(f"   ✓ References removed (starting from page {ref_page + 1})")


# ============================================================================
# MAIN PIPELINE
# ============================================================================
class PDFPipeline:
    def __init__(self):
        self.uploader = PDFUploader()
        self.image_remover = ImageRemover()
        self.table_converter = TableEquationConverter()
        self.content_extractor = ContentExtractor()
        self.reference_remover = ReferenceRemover()
        self.processor = PDFProcessor()
    
    def run_complete_pipeline(self, input_pdf_path):
        """Run all processing steps on a PDF."""
        results = {}
        
        print("\n" + "=" * 80)
        print("PDF PROCESSING PIPELINE - ALL STEPS")
        print("=" * 80 + "\n")
        
        try:
            # Step 1: Upload PDF
            print("\n[STEP 1] Uploading PDF...")
            print("-" * 80)
            uploaded_path = self.uploader.upload_pdf(input_pdf_path)
            results['uploaded'] = uploaded_path
            
            # Step 2: Remove Images
            print("\n[STEP 2] Removing Images...")
            print("-" * 80)
            no_images_path = "processed_pdfs/step2_no_images.pdf"
            self.image_remover.remove_images(uploaded_path, no_images_path)
            results['no_images'] = no_images_path
            
            # Step 3: Convert Tables and Equations to Text
            print("\n[STEP 3] Extracting Tables and Equations...")
            print("-" * 80)
            tables_text = "processed_pdfs/step3_tables_equations.txt"
            self.table_converter.convert_and_save(uploaded_path, tables_text)
            results['tables_equations'] = tables_text
            
            # Step 4: Extract Meaningful Content
            print("\n[STEP 4] Extracting Meaningful Content...")
            print("-" * 80)
            content_text = "processed_pdfs/step4_meaningful_content.txt"
            self.content_extractor.save_extracted_content(uploaded_path, content_text)
            results['meaningful_content'] = content_text
            
            # Step 5: Remove References
            print("\n[STEP 5] Removing References Section...")
            print("-" * 80)
            no_refs_path = "processed_pdfs/step5_no_references.pdf"
            self.reference_remover.remove_references(no_images_path, no_refs_path)
            results['no_references'] = no_refs_path
            
            # Step 6: Final Processing
            print("\n[STEP 6] Creating Final PDF...")
            print("-" * 80)
            final_pdf = self.processor.process_pdf_complete(
                uploaded_path, 
                f"final_processed_{Path(input_pdf_path).name}"
            )
            results['final_pdf'] = final_pdf
            
            # Summary
            print("\n" + "=" * 80)
            print("PIPELINE COMPLETE - SUMMARY")
            print("=" * 80)
            print("\nGenerated Files:")
            print(f"  1. Uploaded PDF: {results['uploaded']}")
            print(f"  2. PDF without images: {results['no_images']}")
            print(f"  3. Tables & Equations (text): {results['tables_equations']}")
            print(f"  4. Meaningful content (text): {results['meaningful_content']}")
            print(f"  5. PDF without references: {results['no_references']}")
            print(f"  6. Final processed PDF: {results['final_pdf']}")
            print("\n" + "=" * 80 + "\n")
            
            return results
            
        except Exception as e:
            print(f"\n❌ Error in pipeline: {e}")
            import traceback
            traceback.print_exc()
            return None


def main():
    """Main entry point for the script."""
    print("\n" + "=" * 80)
    print("PDF PROCESSING PIPELINE")
    print("=" * 80)
    print("\nThis pipeline will:")
    print("  1. Upload your PDF")
    print("  2. Remove all images")
    print("  3. Extract tables and equations to text")
    print("  4. Extract meaningful content (no examples, metadata, links)")
    print("  5. Remove references section")
    print("  6. Create final processed PDF")
    print("\n" + "=" * 80 + "\n")
    
    if len(sys.argv) > 1:
        pdf_path = sys.argv[1]
    else:
        pdf_path = input("Enter the path to your PDF file: ").strip()
    
    if not Path(pdf_path).exists():
        print(f"❌ Error: File not found: {pdf_path}")
        return
    
    pipeline = PDFPipeline()
    results = pipeline.run_complete_pipeline(pdf_path)
    
    if results:
        print("✅ All steps completed successfully!")
        print(f"\nYour final processed PDF is ready: {results['final_pdf']}")
    else:
        print("❌ Pipeline failed. Check the errors above.")


if __name__ == "__main__":
    main()