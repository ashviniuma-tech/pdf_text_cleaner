from flask import Flask, request, send_file, render_template_string, flash, redirect, url_for
import pdfplumber
import ollama
from reportlab.lib.pagesizes import letter
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, PageBreak
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import inch
from reportlab.lib.enums import TA_LEFT, TA_CENTER, TA_JUSTIFY
import os
import io
import re

app = Flask(__name__)
app.secret_key = 'your_secret_key_change_this_in_production'
app.config['MAX_CONTENT_LENGTH'] = 50 * 1024 * 1024

def extract_full_text(pdf_file):
    """Extract complete text from PDF preserving structure"""
    full_text = ""
    with pdfplumber.open(pdf_file) as pdf:
        for page_num, page in enumerate(pdf.pages):
            text = page.extract_text() or ""
            full_text += text + "\n\n"
    return full_text

def identify_section_boundaries(text):
    """
    Intelligently identify where sections start in a research paper.
    Returns a list of (heading, start_position) tuples.
    """
    lines = text.split('\n')
    section_markers = []
    
    # Common research paper section patterns
    section_patterns = [
        # Numbered sections: "1. Introduction", "2.1 Background"
        r'^(\d+\.?\s+[A-Z][a-zA-Z\s]+)$',
        r'^(\d+\.\d+\.?\s+[A-Z][a-zA-Z\s]+)$',
        
        # All caps sections: "ABSTRACT", "INTRODUCTION"
        r'^([A-Z][A-Z\s]{2,30})$',
        
        # Title case without ending punctuation: "Related Work"
        r'^([A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,5})$',
        
        # Roman numerals: "I. Introduction"
        r'^([IVX]+\.?\s+[A-Z][a-zA-Z\s]+)$',
    ]
    
    current_pos = 0
    for i, line in enumerate(lines):
        line_stripped = line.strip()
        
        # Skip very short lines and numbers-only lines
        if len(line_stripped) < 3 or line_stripped.isdigit():
            current_pos += len(line) + 1
            continue
        
        # Check if this line matches a section heading pattern
        is_heading = False
        for pattern in section_patterns:
            if re.match(pattern, line_stripped):
                # Additional validation: should not end with period (unless numbered)
                if not line_stripped.endswith('.') or line_stripped[0].isdigit():
                    # Should not be too long
                    if len(line_stripped.split()) <= 8:
                        is_heading = True
                        break
        
        if is_heading:
            # Clean up the heading
            heading = line_stripped
            # Remove trailing dots from numbered sections
            heading = re.sub(r'(\d+(?:\.\d+)?)\.$', r'\1', heading)
            section_markers.append((heading, current_pos))
        
        current_pos += len(line) + 1
    
    return section_markers

def extract_sections_smart(text):
    """
    Extract sections with their actual headings and content.
    Returns a list of dictionaries with 'heading' and 'content'.
    """
    section_markers = identify_section_boundaries(text)
    
    if not section_markers:
        print("No section markers found, treating entire document as one section")
        return [{"heading": "Full Document", "content": text}]
    
    print(f"Found {len(section_markers)} section markers:")
    for heading, _ in section_markers:
        print(f"  - {heading}")
    
    sections = []
    for i, (heading, start_pos) in enumerate(section_markers):
        # Determine end position
        if i < len(section_markers) - 1:
            end_pos = section_markers[i + 1][1]
        else:
            end_pos = len(text)
        
        # Extract content between this section and the next
        content = text[start_pos:end_pos].strip()
        
        # Remove the heading from the content
        content_lines = content.split('\n')
        if content_lines:
            content_lines = content_lines[1:]  # Skip first line (the heading itself)
        content = '\n'.join(content_lines).strip()
        
        sections.append({
            "heading": heading,
            "content": content
        })
    
    return sections

def clean_content_with_llm(heading, raw_content):
    """
    Use LLM to extract clean, essential content for a specific section.
    This processes ONE section at a time for better quality.
    """
    # Limit content length
    content_to_process = raw_content[:6000] if len(raw_content) > 6000 else raw_content
    
    prompt = f"""You are extracting content from a research paper section. Your job is to extract ONLY the essential, meaningful content that explains the research.

SECTION HEADING: {heading}

INSTRUCTIONS:
1. Extract the core information from this section
2. Write it as clear, coherent paragraphs (not bullet points)
3. REMOVE completely:
   - Image captions (e.g., "Figure 1: ...", "Fig. 2 shows...")
   - Citation numbers like [1], [2], (Smith et al., 2020)
   - URLs and hyperlinks
   - Page numbers, headers, footers
   - Author names and affiliations (unless discussing their work)
   - Table titles and raw table data
   
4. For TABLES: Convert to natural language
   - Example: Instead of showing a table, write "The results showed that Method A achieved 85% accuracy, Method B achieved 90%, and Method C achieved 92%"
   
5. For EQUATIONS/FORMULAS: Describe them in plain text
   - Example: Instead of "F = ma", write "The force equals mass multiplied by acceleration"
   - If the equation is complex, describe what it represents
   
6. KEEP and explain clearly:
   - Main concepts and definitions
   - Methodology and approaches
   - Key findings and results
   - Important conclusions
   - Research contributions

7. Make the content readable and understandable on its own
8. Use complete sentences and proper paragraphs
9. Do NOT add your own commentary or analysis
10. Output ONLY the cleaned content, no preamble or explanation

ORIGINAL CONTENT:
{content_to_process}

CLEANED CONTENT (write naturally, as readable paragraphs):"""

    try:
        print(f"  Processing section: {heading}")
        response = ollama.generate(
            model='llama3.2',
            prompt=prompt,
            options={
                'temperature': 0.2,
                'top_p': 0.9,
                'num_predict': 3000,
            }
        )
        
        cleaned = response['response'].strip()
        
        # Remove common LLM prefixes
        prefixes_to_remove = [
            "Here is the cleaned content:",
            "Cleaned content:",
            "Here is the extracted content:",
            "The cleaned content is:",
            "CLEANED CONTENT:",
        ]
        
        for prefix in prefixes_to_remove:
            if cleaned.lower().startswith(prefix.lower()):
                cleaned = cleaned[len(prefix):].strip()
        
        # If LLM returned nothing useful, use original but clean it minimally
        if len(cleaned) < 50:
            print(f"  Warning: LLM returned very short content for {heading}")
            cleaned = raw_content[:1000]
        
        return cleaned
        
    except Exception as e:
        print(f"  Error processing {heading}: {e}")
        # Return original content but trim it
        return raw_content[:1000]

def process_research_paper(text):
    """
    Main processing function for research papers.
    Returns a list of sections with cleaned content.
    """
    print("\n=== STEP 1: Identifying sections ===")
    sections = extract_sections_smart(text)
    
    print(f"\n=== STEP 2: Processing {len(sections)} sections with LLM ===")
    processed_sections = []
    
    for i, section in enumerate(sections):
        heading = section['heading']
        raw_content = section['content']
        
        print(f"\n[{i+1}/{len(sections)}] Processing: {heading}")
        print(f"  Raw content length: {len(raw_content)} characters")
        
        # Clean the content using LLM
        cleaned_content = clean_content_with_llm(heading, raw_content)
        
        print(f"  Cleaned content length: {len(cleaned_content)} characters")
        
        processed_sections.append({
            "heading": heading,
            "content": cleaned_content
        })
    
    return processed_sections

def create_output_pdf(sections, original_filename="document"):
    """Create a clean, professional PDF with extracted content"""
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer, 
        pagesize=letter, 
        topMargin=1*inch, 
        bottomMargin=1*inch,
        leftMargin=1*inch,
        rightMargin=1*inch
    )
    
    styles = getSampleStyleSheet()
    
    # Define styles
    title_style = ParagraphStyle(
        'CustomTitle',
        parent=styles['Title'],
        fontSize=20,
        textColor='#000000',
        spaceAfter=30,
        alignment=TA_CENTER,
        fontName='Helvetica-Bold'
    )
    
    heading_style = ParagraphStyle(
        'CustomHeading',
        parent=styles['Heading1'],
        fontSize=14,
        textColor='#1a1a1a',
        spaceAfter=12,
        spaceBefore=20,
        fontName='Helvetica-Bold',
        alignment=TA_LEFT
    )
    
    content_style = ParagraphStyle(
        'CustomContent',
        parent=styles['Normal'],
        fontSize=11,
        textColor='#000000',
        spaceAfter=12,
        alignment=TA_JUSTIFY,
        leading=16,
        fontName='Times-Roman'
    )
    
    story = []
    
    # Add title
    story.append(Paragraph(f"Extracted Content: {original_filename}", title_style))
    story.append(Spacer(1, 0.3 * inch))
    
    # Add each section
    for i, section in enumerate(sections):
        heading = section.get('heading', f'Section {i+1}')
        content = section.get('content', '').strip()
        
        # Add heading
        try:
            # Escape XML special characters
            safe_heading = (heading
                .replace('&', '&amp;')
                .replace('<', '&lt;')
                .replace('>', '&gt;')
                .replace('"', '&quot;')
                .replace("'", '&apos;'))
            story.append(Paragraph(safe_heading, heading_style))
        except Exception as e:
            print(f"Error adding heading '{heading}': {e}")
            story.append(Paragraph(f"Section {i+1}", heading_style))
        
        # Add content
        if content:
            try:
                # Escape XML special characters and clean up
                safe_content = (content
                    .replace('&', '&amp;')
                    .replace('<', '&lt;')
                    .replace('>', '&gt;')
                    .replace('"', '&quot;')
                    .replace("'", '&apos;'))
                
                # Remove problematic Unicode characters
                safe_content = ''.join(char if ord(char) < 65536 else ' ' for char in safe_content)
                
                # Split into paragraphs and add each
                paragraphs = safe_content.split('\n\n')
                for para in paragraphs:
                    para = para.strip()
                    if para:
                        story.append(Paragraph(para, content_style))
                        story.append(Spacer(1, 0.1 * inch))
                        
            except Exception as e:
                print(f"Error adding content for '{heading}': {e}")
                story.append(Paragraph("Content could not be processed.", content_style))
        
        # Add spacing between sections
        story.append(Spacer(1, 0.3 * inch))
    
    # Build PDF
    try:
        doc.build(story)
        buffer.seek(0)
        return buffer
    except Exception as e:
        print(f"Error building PDF: {e}")
        # Create minimal error PDF
        buffer = io.BytesIO()
        doc = SimpleDocTemplate(buffer, pagesize=letter)
        story = [Paragraph("Error generating PDF. Check console for details.", content_style)]
        doc.build(story)
        buffer.seek(0)
        return buffer

HTML = '''
<!doctype html>
<html>
<head>
    <title>Research Paper Content Extractor</title>
    <style>
        * {
            margin: 0;
            padding: 0;
            box-sizing: border-box;
        }
        
        body {
            font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Arial, sans-serif;
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            min-height: 100vh;
            display: flex;
            align-items: center;
            justify-content: center;
            padding: 20px;
        }
        
        .container {
            background: white;
            padding: 40px;
            border-radius: 16px;
            box-shadow: 0 20px 60px rgba(0,0,0,0.3);
            max-width: 600px;
            width: 100%;
        }
        
        h1 {
            color: #2d3748;
            text-align: center;
            margin-bottom: 10px;
            font-size: 28px;
        }
        
        .subtitle {
            color: #718096;
            text-align: center;
            margin-bottom: 30px;
            font-size: 16px;
        }
        
        .features {
            background: #f7fafc;
            padding: 20px;
            border-radius: 8px;
            margin: 25px 0;
            border-left: 4px solid #667eea;
        }
        
        .features h3 {
            color: #2d3748;
            font-size: 16px;
            margin-bottom: 12px;
        }
        
        .features ul {
            list-style: none;
            padding: 0;
        }
        
        .features li {
            color: #4a5568;
            padding: 6px 0;
            font-size: 14px;
            display: flex;
            align-items: center;
        }
        
        .features li:before {
            content: "✓";
            color: #48bb78;
            font-weight: bold;
            margin-right: 10px;
            font-size: 16px;
        }
        
        form {
            margin: 25px 0;
        }
        
        .upload-area {
            border: 3px dashed #cbd5e0;
            border-radius: 8px;
            padding: 40px 20px;
            text-align: center;
            transition: all 0.3s;
            cursor: pointer;
            background: #f7fafc;
        }
        
        .upload-area:hover {
            border-color: #667eea;
            background: #edf2f7;
        }
        
        .upload-area.dragover {
            border-color: #667eea;
            background: #e6f2ff;
        }
        
        input[type=file] {
            display: none;
        }
        
        .upload-icon {
            font-size: 48px;
            color: #cbd5e0;
            margin-bottom: 10px;
        }
        
        .upload-text {
            color: #4a5568;
            font-size: 14px;
        }
        
        .file-name {
            margin-top: 15px;
            color: #667eea;
            font-weight: 600;
            font-size: 14px;
        }
        
        input[type=submit] {
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            color: white;
            border: none;
            padding: 14px 32px;
            cursor: pointer;
            border-radius: 8px;
            font-size: 16px;
            font-weight: 600;
            width: 100%;
            margin-top: 20px;
            transition: transform 0.2s, box-shadow 0.2s;
        }
        
        input[type=submit]:hover {
            transform: translateY(-2px);
            box-shadow: 0 10px 20px rgba(102, 126, 234, 0.4);
        }
        
        input[type=submit]:active {
            transform: translateY(0);
        }
        
        input[type=submit]:disabled {
            background: #cbd5e0;
            cursor: not-allowed;
            transform: none;
        }
        
        .error {
            background: #fff5f5;
            border-left: 4px solid #fc8181;
            color: #c53030;
            padding: 12px 16px;
            margin: 15px 0;
            border-radius: 4px;
            font-size: 14px;
        }
        
        .note {
            background: #fffaf0;
            border-left: 4px solid #ed8936;
            color: #744210;
            padding: 12px 16px;
            margin: 15px 0;
            border-radius: 4px;
            font-size: 13px;
        }
    </style>
</head>
<body>
    <div class="container">
        <h1>📄 Research Paper Extractor</h1>
        <p class="subtitle">AI-powered content extraction for academic papers</p>
        
        <div class="features">
            <h3>What this tool does:</h3>
            <ul>
                <li>Automatically detects section headings (Abstract, Introduction, etc.)</li>
                <li>Extracts clean, essential content under each section</li>
                <li>Removes images, captions, citations, and references</li>
                <li>Converts tables and equations to readable text</li>
                <li>Produces a clean PDF with original structure preserved</li>
            </ul>
        </div>
        
        <form method="post" enctype="multipart/form-data" id="uploadForm">
            <label for="file-input">
                <div class="upload-area" id="uploadArea">
                    <div class="upload-icon">📎</div>
                    <div class="upload-text">
                        <strong>Click to upload</strong> or drag and drop<br>
                        <span style="font-size: 12px; color: #a0aec0;">PDF files only (max 50MB)</span>
                    </div>
                    <div class="file-name" id="fileName"></div>
                </div>
            </label>
            <input type="file" name="file" id="file-input" accept=".pdf" required>
            <input type="submit" value="Extract Content" id="submitBtn">
        </form>
        
        <div class="note">
            <strong>⏱️ Processing time:</strong> Large research papers may take 2-5 minutes to process as each section is analyzed by AI.
        </div>
        
        {% with messages = get_flashed_messages() %}
          {% if messages %}
            {% for message in messages %}
              <div class="error">❌ {{ message }}</div>
            {% endfor %}
          {% endif %}
        {% endwith %}
    </div>
    
    <script>
        const fileInput = document.getElementById('file-input');
        const uploadArea = document.getElementById('uploadArea');
        const fileName = document.getElementById('fileName');
        const submitBtn = document.getElementById('submitBtn');
        
        uploadArea.addEventListener('click', () => fileInput.click());
        
        fileInput.addEventListener('change', (e) => {
            if (e.target.files.length > 0) {
                fileName.textContent = '📄 ' + e.target.files[0].name;
            }
        });
        
        // Drag and drop
        uploadArea.addEventListener('dragover', (e) => {
            e.preventDefault();
            uploadArea.classList.add('dragover');
        });
        
        uploadArea.addEventListener('dragleave', () => {
            uploadArea.classList.remove('dragover');
        });
        
        uploadArea.addEventListener('drop', (e) => {
            e.preventDefault();
            uploadArea.classList.remove('dragover');
            if (e.dataTransfer.files.length > 0) {
                fileInput.files = e.dataTransfer.files;
                fileName.textContent = '📄 ' + e.dataTransfer.files[0].name;
            }
        });
        
        // Show processing state
        document.getElementById('uploadForm').addEventListener('submit', () => {
            submitBtn.value = 'Processing... Please wait';
            submitBtn.disabled = true;
        });
    </script>
</body>
</html>
'''

@app.route('/', methods=['GET', 'POST'])
def upload():
    if request.method == 'POST':
        file = request.files.get('file')
        if not file or not file.filename.endswith('.pdf'):
            flash('Please upload a valid PDF file.')
            return redirect(url_for('upload'))
        
        original_filename = file.filename.replace('.pdf', '')
        temp_path = 'temp_upload.pdf'
        file.save(temp_path)
        
        try:
            print("\n" + "="*60)
            print(f"Processing: {file.filename}")
            print("="*60)
            
            # Extract text
            print("\nExtracting text from PDF...")
            full_text = extract_full_text(temp_path)
            
            if not full_text.strip():
                flash('No text content found in PDF.')
                os.remove(temp_path)
                return redirect(url_for('upload'))
            
            print(f"Extracted {len(full_text)} characters")
            
            # Process with intelligent extraction
            processed_sections = process_research_paper(full_text)
            
            if not processed_sections:
                flash('Could not extract structured content from PDF.')
                os.remove(temp_path)
                return redirect(url_for('upload'))
            
            print(f"\n=== STEP 3: Generating PDF ===")
            print(f"Creating PDF with {len(processed_sections)} sections")
            
            # Create output PDF
            pdf_buffer = create_output_pdf(processed_sections, original_filename)
            os.remove(temp_path)
            
            print("\n✓ Processing complete!")
            print("="*60 + "\n")
            
            return send_file(
                pdf_buffer,
                as_attachment=True,
                download_name=f'{original_filename}_extracted.pdf',
                mimetype='application/pdf'
            )
        except Exception as e:
            if os.path.exists(temp_path):
                os.remove(temp_path)
            flash(f'Error processing PDF: {str(e)}')
            print(f"\n✗ Error: {str(e)}")
            import traceback
            traceback.print_exc()
            return redirect(url_for('upload'))
    
    return render_template_string(HTML)

if __name__ == '__main__':
    print("\n" + "="*60)
    print("Research Paper Content Extractor")
    print("="*60)
    print("Server starting on http://0.0.0.0:5000")
    print("="*60 + "\n")
    app.run(debug=True, host='0.0.0.0', port=5000)