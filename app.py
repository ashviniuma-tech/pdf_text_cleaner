from flask import Flask, request, send_file, render_template_string, flash, redirect, url_for
import pdfplumber
import re
from collections import OrderedDict
import ollama
from reportlab.lib.pagesizes import letter
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import inch
from reportlab.lib.enums import TA_LEFT, TA_CENTER
import os
import io

app = Flask(__name__)
app.secret_key = 'your_secret_key_change_this_in_production'
app.config['MAX_CONTENT_LENGTH'] = 50 * 1024 * 1024

def is_table_content(line):
    """Detect if a line is likely part of a table"""
    # Multiple consecutive spaces or tabs (common in tables)
    if re.search(r'\s{3,}', line) or '\t' in line:
        return True
    # Lines with multiple numbers separated by spaces
    if re.search(r'\d+\s+\d+\s+\d+', line):
        return True
    # Lines with pipe characters (markdown tables)
    if '|' in line and line.count('|') > 1:
        return True
    # Lines that are mostly numbers and spaces
    numbers = re.findall(r'\d+', line)
    if len(numbers) > 3 and len(line.split()) < 10:
        return True
    return False

def is_figure_reference(line):
    """Detect figure or image references"""
    patterns = [
        r'^\s*fig(?:ure)?\.?\s*\d+',
        r'^\s*image\s*\d+',
        r'^\s*chart\s*\d+',
        r'^\s*graph\s*\d+',
        r'see\s+fig(?:ure)?\.?\s*\d+',
        r'shown\s+in\s+fig(?:ure)?\.?\s*\d+',
    ]
    return any(re.search(pattern, line, re.IGNORECASE) for pattern in patterns)

def is_example_content(line):
    """Detect example sections that should be filtered"""
    patterns = [
        r'^\s*example\s*\d*:',
        r'^\s*e\.g\.',
        r'^\s*for\s+example',
        r'^\s*for\s+instance',
    ]
    return any(re.search(pattern, line, re.IGNORECASE) for pattern in patterns)

def is_reference_line(line):
    """Detect bibliography/reference lines"""
    # Common reference patterns
    if re.match(r'^\[\d+\]', line):
        return True
    if re.search(r'\(\d{4}\)', line) and any(word in line.lower() for word in ['et al', 'journal', 'proceedings']):
        return True
    return False

def should_keep_line(line):
    """Determine if a line contains meaningful content"""
    # Skip very short lines
    if len(line.strip()) < 10:
        return False
    
    # Skip page numbers
    if re.match(r'^\d+$', line.strip()):
        return False
    
    # Skip table content
    if is_table_content(line):
        return False
    
    # Skip figure references
    if is_figure_reference(line):
        return False
    
    # Skip reference lines
    if is_reference_line(line):
        return False
    
    # Skip lines that are just URLs
    if line.strip().startswith('http'):
        return False
    
    # Keep substantial text content
    words = line.split()
    if len(words) >= 5:
        return True
    
    return False

def extract_sections(pdf_file):
    sections = OrderedDict()
    current_main_heading = None
    current_sub_heading = None
    skip_example_mode = False
    
    with pdfplumber.open(pdf_file) as pdf:
        for page in pdf.pages:
            text = page.extract_text() or ""
            lines = [line.strip() for line in text.split("\n") if line.strip()]
            
            for line in lines:
                # Toggle example skipping mode
                if is_example_content(line):
                    skip_example_mode = True
                    continue
                
                # Exit example mode when we hit a new heading or substantial content
                if skip_example_mode and (re.match(r'^[0-9]+\.', line) or line.isupper()):
                    skip_example_mode = False
                
                if skip_example_mode:
                    continue
                
                # Skip very short lines and page numbers
                if re.match(r'^\d+$', line) or len(line) < 3:
                    continue
                
                # Detect main headings
                is_main_heading = (
                    re.match(r'^[0-9]+\.?\s+[A-Z]', line) or
                    re.match(r'^[IVX]+\.?\s+[A-Z]', line) or
                    (line.isupper() and len(line.split()) <= 6 and len(line) > 3 and 
                     not is_table_content(line))
                )
                
                # Detect sub-headings
                is_sub_heading = (
                    re.match(r'^[0-9]+\.[0-9]+', line) or
                    re.match(r'^[a-z]\)', line, re.IGNORECASE) or
                    (line[0].isupper() and not line.isupper() and 
                     len(line.split()) <= 10 and not line.endswith('.') and
                     not is_table_content(line))
                )
                
                if is_main_heading:
                    current_main_heading = line
                    current_sub_heading = None
                    skip_example_mode = False
                    if current_main_heading not in sections:
                        sections[current_main_heading] = {'content': [], 'subsections': OrderedDict()}
                
                elif is_sub_heading and current_main_heading:
                    current_sub_heading = line
                    skip_example_mode = False
                    if current_sub_heading not in sections[current_main_heading]['subsections']:
                        sections[current_main_heading]['subsections'][current_sub_heading] = []
                
                else:
                    # Only add meaningful content
                    if should_keep_line(line):
                        if current_sub_heading:
                            sections[current_main_heading]['subsections'][current_sub_heading].append(line)
                        elif current_main_heading:
                            sections[current_main_heading]['content'].append(line)
    
    # Combine content into coherent text
    structured_sections = OrderedDict()
    for main_heading, data in sections.items():
        structured_sections[main_heading] = {
            'content': " ".join(data['content']),
            'subsections': {}
        }
        for sub_heading, sub_content in data['subsections'].items():
            # Only include subsections with meaningful content
            combined_content = " ".join(sub_content)
            if len(combined_content.strip()) > 20:
                structured_sections[main_heading]['subsections'][sub_heading] = combined_content
    
    return structured_sections

def summarize_text(text, is_subsection=False):
    """Summarize text using Ollama, focusing on meaningful content"""
    if len(text.strip()) < 50:
        return text
    
    # Limit text length for API call
    text_to_summarize = text[:4000] if len(text) > 4000 else text
    
    if is_subsection:
        prompt = f"""Summarize this subsection in 2-3 clear sentences. Focus ONLY on:
- Main concepts and key findings
- Important methodologies or approaches
- Significant conclusions or results

IGNORE and do NOT mention:
- Tables, figures, charts, or graphs
- References or citations
- Examples or case studies
- Statistical data in tabular form

Content: {text_to_summarize}

Summary:"""
    else:
        prompt = f"""Summarize this section in 3-4 clear sentences. Focus ONLY on:
- Core ideas and primary arguments
- Essential methodology or framework
- Key findings or conclusions
- Main contributions

IGNORE and do NOT mention:
- Tables, figures, charts, or graphs
- References or citations
- Detailed examples
- Raw statistical data

Content: {text_to_summarize}

Summary:"""
    
    try:
        response = ollama.generate(
            model='llama3.2',
            prompt=prompt,
            options={
                'temperature': 0.3,
                'top_p': 0.9,
                'num_predict': 200,
            }
        )
        summary = response['response'].strip()
        
        # Clean up the summary
        summary = re.sub(r'^(Summary:|Here is|This section|The section)', '', summary, flags=re.IGNORECASE).strip()
        summary = re.sub(r'\s+', ' ', summary)  # Normalize whitespace
        
        return summary if summary else text[:300] + "..."
    except Exception as e:
        print(f"Summarization error: {e}")
        return text[:300] + "..."

def create_summary_pdf(sections):
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=letter, topMargin=0.75*inch, bottomMargin=0.75*inch)
    
    styles = getSampleStyleSheet()
    
    main_heading_style = ParagraphStyle(
        'MainHeading',
        parent=styles['Heading1'],
        fontSize=14,
        textColor='#1a1a1a',
        spaceAfter=12,
        spaceBefore=16,
        fontName='Helvetica-Bold',
        alignment=TA_LEFT
    )
    
    sub_heading_style = ParagraphStyle(
        'SubHeading',
        parent=styles['Heading2'],
        fontSize=12,
        textColor='#333333',
        spaceAfter=8,
        spaceBefore=12,
        fontName='Helvetica-Bold',
        leftIndent=0.25*inch,
        alignment=TA_LEFT
    )
    
    content_style = ParagraphStyle(
        'Content',
        parent=styles['Normal'],
        fontSize=10,
        textColor='#000000',
        spaceAfter=10,
        leftIndent=0.25*inch,
        alignment=TA_LEFT,
        leading=14
    )
    
    subsection_content_style = ParagraphStyle(
        'SubContent',
        parent=styles['Normal'],
        fontSize=10,
        textColor='#000000',
        spaceAfter=8,
        leftIndent=0.5*inch,
        alignment=TA_LEFT,
        leading=14
    )
    
    title_style = ParagraphStyle(
        'Title',
        parent=styles['Title'],
        fontSize=18,
        textColor='#000000',
        spaceAfter=24,
        alignment=TA_CENTER,
        fontName='Helvetica-Bold'
    )
    
    story = []
    
    story.append(Paragraph("Document Summary", title_style))
    story.append(Spacer(1, 0.3 * inch))
    
    for main_heading, data in sections.items():
        story.append(Paragraph(main_heading, main_heading_style))
        
        if data['content'].strip():
            summary = summarize_text(data['content'], is_subsection=False)
            story.append(Paragraph(summary, content_style))
        
        for sub_heading, sub_content in data['subsections'].items():
            story.append(Paragraph(sub_heading, sub_heading_style))
            if sub_content.strip():
                summary = summarize_text(sub_content, is_subsection=True)
                story.append(Paragraph(summary, subsection_content_style))
        
        story.append(Spacer(1, 0.2 * inch))
    
    doc.build(story)
    buffer.seek(0)
    return buffer

HTML = '''
<!doctype html>
<html>
<head>
    <title>PDF Summary Generator</title>
    <style>
        body { 
            font-family: Arial, sans-serif; 
            max-width: 600px; 
            margin: 50px auto; 
            padding: 20px; 
            background-color: #f5f5f5;
        }
        .container {
            background: white;
            padding: 30px;
            border-radius: 8px;
            box-shadow: 0 2px 10px rgba(0,0,0,0.1);
        }
        h1 { 
            color: #333; 
            text-align: center;
        }
        p {
            color: #666;
            text-align: center;
        }
        form { 
            margin: 20px 0; 
            text-align: center;
        }
        input[type=file] { 
            margin: 10px 0; 
            padding: 10px;
            border: 2px dashed #ccc;
            border-radius: 4px;
            width: 100%;
            box-sizing: border-box;
        }
        input[type=submit] { 
            background: #007bff; 
            color: white; 
            border: none; 
            padding: 12px 30px; 
            cursor: pointer;
            border-radius: 4px;
            font-size: 16px;
            margin-top: 10px;
        }
        input[type=submit]:hover { 
            background: #0056b3; 
        }
        .error { 
            color: red; 
            margin: 10px 0; 
            list-style: none;
            padding: 0;
        }
    </style>
</head>
<body>
    <div class="container">
        <h1>PDF Summary Generator</h1>
        <p>Upload a PDF document to generate a structured summary with headings and subheadings.</p>
        <p style="font-size: 12px; color: #999;">Automatically filters out tables, images, and examples.</p>
        <form method=post enctype=multipart/form-data>
            <input type=file name=file accept=".pdf" required>
            <br>
            <input type=submit value="Generate Summary">
        </form>
        {% with messages = get_flashed_messages() %}
          {% if messages %}
            <ul class="error">
            {% for message in messages %}
              <li>{{ message }}</li>
            {% endfor %}
            </ul>
          {% endif %}
        {% endwith %}
    </div>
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
        
        temp_path = 'temp_upload.pdf'
        file.save(temp_path)
        
        try:
            print("Extracting sections...")
            sections = extract_sections(temp_path)
            
            if not sections:
                flash('No sections found in PDF.')
                os.remove(temp_path)
                return redirect(url_for('upload'))
            
            print(f"Found {len(sections)} main sections")
            print("Generating summaries...")
            
            pdf_buffer = create_summary_pdf(sections)
            os.remove(temp_path)
            
            return send_file(
                pdf_buffer,
                as_attachment=True,
                download_name='summary.pdf',
                mimetype='application/pdf'
            )
        except Exception as e:
            if os.path.exists(temp_path):
                os.remove(temp_path)
            flash(f'Error processing PDF: {str(e)}')
            print(f"Error: {str(e)}")
            return redirect(url_for('upload'))
    
    return render_template_string(HTML)

if __name__ == '__main__':
    app.run(debug=True, host='0.0.0.0', port=5000)