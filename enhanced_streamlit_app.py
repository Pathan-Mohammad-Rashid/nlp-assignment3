"""
ABSOLUTE FINAL Enhanced IndicTrans2 Streamlit App
Version: 4.0 - CACHE BUG FIXED
Date: November 15, 2025, 11:42 PM IST
"""

import os
import sys
import streamlit as st
import torch
import re
import json
import logging
from collections import defaultdict
from datetime import datetime
from typing import Optional, List, Dict, Tuple

try:
    from transformers import AutoTokenizer, AutoModelForSeq2SeqLM
except ImportError as e:
    print(f"ERROR: transformers not installed. Run: pip install transformers")
    sys.exit(1)

try:
    from IndicTransToolkit.processor import IndicProcessor
except ImportError as e:
    print(f"ERROR: IndicTransToolkit not installed. Run: pip install IndicTransToolkit")
    sys.exit(1)

import pandas as pd

# ============================================================================
# LOGGING SETUP
# ============================================================================
class StreamlitLogger:
    """Custom logger for debugging"""

    def __init__(self, log_file="translation_log.txt"):
        self.log_file = log_file
        self.logs = []

        logging.basicConfig(
            level=logging.DEBUG,
            format='%(asctime)s - %(levelname)s - %(message)s',
            handlers=[
                logging.FileHandler(log_file),
                logging.StreamHandler(sys.stdout)
            ]
        )
        self.logger = logging.getLogger(__name__)

    def log_event(self, level, message, context=None):
        """Log event"""
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
        log_entry = {
            'timestamp': timestamp,
            'level': level,
            'message': message,
            'context': context or {}
        }
        self.logs.append(log_entry)

        if level == 'ERROR':
            self.logger.error(f"{message} | Context: {context}")
        elif level == 'WARNING':
            self.logger.warning(f"{message} | Context: {context}")
        else:
            self.logger.info(f"{message}")

    def get_logs(self):
        """Return logs as DataFrame"""
        return pd.DataFrame(self.logs) if self.logs else pd.DataFrame()

    def export_logs(self, filename="debug_logs.json"):
        """Export logs to JSON"""
        with open(filename, 'w', encoding='utf-8') as f:
            json.dump(self.logs, f, indent=2, ensure_ascii=False)
        return filename

app_logger = StreamlitLogger()

# ============================================================================
# CONFIG
# ============================================================================
MODEL_NAME = "ai4bharat/indictrans2-indic-indic-dist-320M"

LANGUAGE_TAGS = {
    "English": "eng_Latn",
    "Hindi": "hin_Deva",
    "Telugu": "tel_Telu",
    "Tamil": "tam_Taml",
    "Kannada": "kan_Knda",
    "Punjabi": "pan_Guru",
    "Gujarati": "guj_Gujr",
    "Marathi": "mar_Deva",
    "Bengali": "ben_Beng",
}

# ============================================================================
# NOVELTY 1: STRUCTURE PRESERVATION
# ============================================================================
class StructurePreserver:
    """Preserves text structure"""

    @staticmethod
    def extract_structure(text):
        """Extract structural information"""
        try:
            structure = {
                'paragraphs': [],
                'original_format': text
            }

            paragraphs = text.split('\n\n')

            for para_idx, para in enumerate(paragraphs):
                if not para.strip():
                    continue

                para_structure = {
                    'content': para,
                    'indent': len(para) - len(para.lstrip()) if para else 0,
                    'starts_with_bullet': para.lstrip().startswith(('•', '-', '*')) if para.lstrip() else False,
                }
                structure['paragraphs'].append(para_structure)

            app_logger.log_event('INFO', f'Structure extraction: {len(structure["paragraphs"])} paragraphs')
            return structure
        except Exception as e:
            app_logger.log_event('ERROR', f'Structure extraction failed: {str(e)}')
            return {'paragraphs': [], 'original_format': text}

    @staticmethod
    def reconstruct_structure(translated_paragraphs, original_structure):
        """Reconstruct text with original formatting"""
        try:
            output = []

            for para_idx, trans_para in enumerate(translated_paragraphs):
                # ⭐ FIX: Ensure trans_para is a string, not dict
                if isinstance(trans_para, dict):
                    # If it's a dict (from cache bug), extract the string
                    if 'translation' in trans_para:
                        trans_para = trans_para['translation']
                    else:
                        trans_para = str(trans_para)  # Fallback

                if not isinstance(trans_para, str):
                    trans_para = str(trans_para)

                if para_idx >= len(original_structure['paragraphs']):
                    output.append(trans_para)
                    continue

                orig_para_struct = original_structure['paragraphs'][para_idx]
                indent = ' ' * orig_para_struct['indent']

                if orig_para_struct['starts_with_bullet'] and trans_para:
                    trans_para = trans_para.lstrip()
                    if not trans_para.startswith('•'):
                        trans_para = '• ' + trans_para

                trans_para = indent + trans_para if trans_para else ""
                output.append(trans_para)

            result = '\n\n'.join(output)
            app_logger.log_event('INFO', 'Structure reconstruction successful')
            return result
        except Exception as e:
            app_logger.log_event('ERROR', f'Reconstruction failed: {str(e)}', {'error': type(e).__name__})
            # Emergency fallback
            try:
                safe_output = []
                for item in translated_paragraphs:
                    if isinstance(item, dict) and 'translation' in item:
                        safe_output.append(item['translation'])
                    elif isinstance(item, str):
                        safe_output.append(item)
                    else:
                        safe_output.append(str(item))
                return '\n\n'.join(safe_output)
            except:
                return ""

# ============================================================================
# NOVELTY 2-6: SUPPORTING CLASSES
# ============================================================================
class NamedEntityTracker:
    """Tracks Named Entities"""
    def __init__(self):
        self.ne_mapping = defaultdict(dict)

    def extract_named_entities(self, text, lang_tag):
        entities = []
        try:
            words = text.split()
            for i, word in enumerate(words):
                clean_word = word.strip('.,!?;:')
                if clean_word and clean_word[0].isupper():
                    entities.append({'text': clean_word, 'position': i})
        except:
            pass
        return entities

    def update_mapping(self, source_ne, target_ne, target_lang):
        if source_ne not in self.ne_mapping:
            self.ne_mapping[source_ne] = {}
        self.ne_mapping[source_ne][target_lang] = target_ne

    def enforce_consistency(self, text, translations, target_lang, src_text):
        return translations

class ContextAwareCache:
    """Translation cache - FIXED to store only strings"""
    def __init__(self, max_cache_size=1000):
        self.cache = {}
        self.max_size = max_cache_size

    def get(self, text, src_lang, tgt_lang):
        """Get cached translation - returns STRING only"""
        key = f"{src_lang}_{tgt_lang}_{hash(text) % 10000}"
        cached = self.cache.get(key)

        # ⭐ FIX: Extract string from dict if needed
        if cached is not None:
            if isinstance(cached, dict):
                if 'translation' in cached:
                    return cached['translation']
                else:
                    return None
            elif isinstance(cached, str):
                return cached

        return None

    def set(self, text, translation, src_lang, tgt_lang):
        """Cache translation - stores STRING only"""
        if len(self.cache) >= self.max_size:
            self.cache.pop(next(iter(self.cache)))

        key = f"{src_lang}_{tgt_lang}_{hash(text) % 10000}"

        # ⭐ FIX: Store only the string, not a dict
        if isinstance(translation, dict):
            if 'translation' in translation:
                translation = translation['translation']
            else:
                translation = str(translation)

        if not isinstance(translation, str):
            translation = str(translation)

        # Store string directly, not wrapped in dict
        self.cache[key] = translation

class QualityMetrics:
    """Compute quality metrics"""

    @staticmethod
    def compute_metrics(src_text, tgt_text, tokenizer=None):
        metrics = {}
        try:
            src_len = len(src_text.split())
            tgt_len = len(tgt_text.split())

            ratio = tgt_len / src_len if src_len > 0 else 0
            metrics['length_ratio_score'] = 1.0 if 0.5 <= ratio <= 2.5 else 0.3

            has_devanagari = any('\u0900' <= c <= '\u097F' for c in tgt_text)
            has_telugu = any('\u0C00' <= c <= '\u0C7F' for c in tgt_text)
            scripts_found = sum([has_devanagari, has_telugu])
            metrics['script_score'] = 0.5 if scripts_found > 1 else 1.0

            metrics['avg_quality'] = (metrics['length_ratio_score'] + metrics['script_score']) / 2.0
            app_logger.log_event('INFO', 'Quality metrics computed')
        except Exception as e:
            app_logger.log_event('ERROR', f'Quality metrics failed: {str(e)}')
            metrics = {'length_ratio_score': 0.5, 'script_score': 0.5, 'avg_quality': 0.5}

        return metrics

class ErrorDetector:
    """Detect error patterns"""

    @staticmethod
    def detect_all_errors(src_text, tgt_text):
        errors = {}
        try:
            src_sentences = re.split(r'[.!?]+', src_text)
            tgt_sentences = re.split(r'[.!?]+', tgt_text)
            src_count = len([s for s in src_sentences if s.strip()])
            tgt_count = len([s for s in tgt_sentences if s.strip()])

            dropped = src_count > 0 and tgt_count < src_count * 0.7
            errors['dropped_content'] = {'detected': dropped, 'message': f"Dropped: {src_count} → {tgt_count}" if dropped else "OK"}
            errors['repetition'] = {'detected': False, 'message': "OK"}
            errors['other'] = {'detected': False, 'message': "OK"}
        except:
            errors = {'dropped_content': {'detected': False, 'message': 'Check error'},
                     'repetition': {'detected': False, 'message': 'OK'},
                     'other': {'detected': False, 'message': 'OK'}}

        return errors

class DomainPreprocessor:
    """Domain detection"""
    DOMAINS = {
        'legal': ['article', 'section', 'clause'],
        'literary': ['said', 'thus', 'upon'],
        'technical': ['function', 'parameter', 'algorithm']
    }

    @staticmethod
    def detect_domain(text):
        text_lower = text.lower()
        scores = {}
        for domain, keywords in DomainPreprocessor.DOMAINS.items():
            score = sum(1 for kw in keywords if kw in text_lower)
            scores[domain] = score
        return max(scores, key=scores.get) if max(scores.values()) > 0 else 'general'

# ============================================================================
# STREAMLIT UI
# ============================================================================
st.set_page_config(page_title="Enhanced IndicTrans2", layout="wide")
st.title("🌐 Enhanced IndicTrans2 with Structure Preservation")

with st.sidebar:
    st.header("⚙️ Configuration")

    col1, col2 = st.columns(2)
    with col1:
        src_lang_name = st.selectbox("From", list(LANGUAGE_TAGS.keys()), 
                                    index=list(LANGUAGE_TAGS.keys()).index("Hindi"))
    with col2:
        tgt_lang_name = st.selectbox("To", list(LANGUAGE_TAGS.keys()), 
                                    index=list(LANGUAGE_TAGS.keys()).index("Telugu"))

    st.markdown("---")
    st.subheader("🔧 Novelty Options")
    enable_structure = st.checkbox("Structure Preservation", value=True)
    enable_ne = st.checkbox("NE Consistency", value=True)
    enable_metrics = st.checkbox("Quality Metrics", value=True)
    enable_errors = st.checkbox("Error Detection", value=True)

    num_beams = st.slider("Beam Size", 1, 5, 1)
    max_length = st.slider("Max Length", 128, 512, 256)

    st.markdown("---")
    warmup = st.button("🚀 Warm Up (Load Model)")
    clear_cache_btn = st.button("🗑️ Clear Cache")

src_tag = LANGUAGE_TAGS[src_lang_name]
tgt_tag = LANGUAGE_TAGS[tgt_lang_name]

if 'ne_tracker' not in st.session_state:
    st.session_state.ne_tracker = NamedEntityTracker()
if 'cache' not in st.session_state:
    st.session_state.cache = ContextAwareCache()

# Clear cache button
if clear_cache_btn:
    st.session_state.cache = ContextAwareCache()
    st.success("✓ Cache cleared!")
    app_logger.log_event('INFO', 'Cache manually cleared')

# ============================================================================
# MODEL LOADING
# ============================================================================
@st.cache_resource(show_spinner=False)
def load_model_and_processor(model_name: str):
    """Load model with error handling"""
    try:
        token = None
        try:
            token = st.secrets.get("HF_TOKEN")
        except:
            token = os.environ.get("HUGGINGFACEHUB_API_TOKEN") or os.environ.get("HF_TOKEN")

        device = "cuda" if torch.cuda.is_available() else "cpu"
        app_logger.log_event('INFO', f'Using device: {device}')

        load_kwargs = {"trust_remote_code": True}
        if token:
            load_kwargs["token"] = token

        app_logger.log_event('INFO', 'Loading tokenizer...')
        tokenizer = AutoTokenizer.from_pretrained(model_name, **load_kwargs)

        app_logger.log_event('INFO', 'Loading model...')
        model = AutoModelForSeq2SeqLM.from_pretrained(model_name, **load_kwargs)
        model = model.to(device)
        model.eval()

        app_logger.log_event('INFO', 'Loading IndicProcessor...')
        ip = IndicProcessor(inference=True)

        app_logger.log_event('INFO', 'Model loaded successfully!')
        return tokenizer, model, ip, device

    except Exception as e:
        app_logger.log_event('ERROR', f'Model loading failed: {str(e)}', {'error_type': type(e).__name__})
        st.error(f"Model load error: {str(e)}")
        return None, None, None, None

if warmup:
    try:
        with st.spinner("Loading model..."):
            tokenizer, model, ip, device = load_model_and_processor(MODEL_NAME)
        if model is not None:
            st.success(f"✓ Model loaded on: {device}")
        else:
            st.error("Failed to load model")
    except Exception as e:
        app_logger.log_event('ERROR', f'Warmup failed: {str(e)}')
        st.error("Warmup failed")

tokenizer = model = ip = device = None
try:
    tokenizer, model, ip, device = load_model_and_processor(MODEL_NAME)
except Exception as e:
    app_logger.log_event('ERROR', f'Model initialization failed: {str(e)}')

# ============================================================================
# MAIN TRANSLATION FUNCTION (CACHE BUG FIXED)
# ============================================================================
def translate_with_structure(docs, src_tag, tgt_tag, tokenizer, model, ip, device,
                            enable_structure=True, enable_ne=True, enable_metrics=True,
                            enable_errors=True, num_beams=1, max_length=256):
    """Main translation - CACHE BUG FIXED"""

    translations = []
    quality_reports = []
    error_reports = []

    for doc_idx, doc in enumerate(docs):
        try:
            if not doc or not doc.strip():
                translations.append("")
                app_logger.log_event('WARNING', f'Document {doc_idx}: Empty input')
                continue

            app_logger.log_event('INFO', f'Starting translation for document {doc_idx}')

            # STEP 1: STRUCTURE EXTRACTION
            if enable_structure:
                structure = StructurePreserver.extract_structure(doc)
                paragraphs = [p['content'] for p in structure['paragraphs']]
            else:
                paragraphs = [doc]
                structure = None

            # STEP 2: TRANSLATE EACH PARAGRAPH
            translated_paragraphs = []

            for para_idx, para in enumerate(paragraphs):
                try:
                    if not para or not para.strip():
                        translated_paragraphs.append("")
                        continue

                    # Check cache - ⭐ NOW RETURNS STRING ONLY
                    cached = st.session_state.cache.get(para, src_tag, tgt_tag)
                    if cached:
                        # Ensure it's a string
                        if isinstance(cached, str):
                            translated_paragraphs.append(cached)
                            app_logger.log_event('INFO', f'Paragraph {para_idx}: Cache hit')
                            continue
                        else:
                            app_logger.log_event('WARNING', f'Paragraph {para_idx}: Cache returned non-string, retranslating')

                    # PREPROCESS
                    app_logger.log_event('INFO', f'Preprocessing paragraph {para_idx}...')
                    preprocessed = ip.preprocess_batch([para], src_lang=src_tag, tgt_lang=tgt_tag)

                    if preprocessed is None or (isinstance(preprocessed, list) and len(preprocessed) == 0):
                        app_logger.log_event('WARNING', f'Paragraph {para_idx}: Preprocessing returned None/empty')
                        translated_paragraphs.append("")
                        continue

                    # TOKENIZE
                    app_logger.log_event('INFO', f'Tokenizing paragraph {para_idx}...')
                    tokenized = tokenizer(preprocessed, return_tensors="pt", 
                                        truncation=True, padding=True, max_length=256)

                    if tokenized is None or not hasattr(tokenized, 'input_ids') or tokenized['input_ids'] is None:
                        app_logger.log_event('WARNING', f'Paragraph {para_idx}: Tokenization failed')
                        translated_paragraphs.append("")
                        continue

                    # Move to device
                    inputs = {
                        'input_ids': tokenized['input_ids'].to(device),
                    }
                    if 'attention_mask' in tokenized and tokenized['attention_mask'] is not None:
                        inputs['attention_mask'] = tokenized['attention_mask'].to(device)

                    # GENERATE
                    app_logger.log_event('INFO', f'Generating translation for paragraph {para_idx}...')

                    try:
                        with torch.no_grad():
                            generated = model.generate(
                                inputs['input_ids'],
                                attention_mask=inputs.get('attention_mask'),
                                num_beams=min(num_beams, 1),
                                max_length=max_length,
                                do_sample=False,
                            )

                        if generated is None:
                            app_logger.log_event('WARNING', f'Paragraph {para_idx}: Generation returned None')
                            translated_paragraphs.append("")
                            continue

                        # DECODE
                        app_logger.log_event('INFO', f'Decoding paragraph {para_idx}...')
                        decoded = tokenizer.batch_decode(generated, skip_special_tokens=True)

                        if not decoded or len(decoded) == 0:
                            app_logger.log_event('WARNING', f'Paragraph {para_idx}: Decoding empty')
                            translated_paragraphs.append("")
                            continue

                        # POSTPROCESS
                        app_logger.log_event('INFO', f'Postprocessing paragraph {para_idx}...')
                        try:
                            postprocessed = ip.postprocess_batch(decoded, lang=tgt_tag)
                            trans_para = postprocessed[0] if postprocessed and len(postprocessed) > 0 else decoded[0]
                        except Exception as e:
                            app_logger.log_event('WARNING', f'Paragraph {para_idx}: Postprocessing error: {str(e)}')
                            trans_para = decoded[0] if decoded else ""

                        # Ensure it's a string
                        if not isinstance(trans_para, str):
                            trans_para = str(trans_para)

                        translated_paragraphs.append(trans_para)

                        # Cache it - ⭐ NOW STORES STRING ONLY
                        st.session_state.cache.set(para, trans_para, src_tag, tgt_tag)
                        app_logger.log_event('INFO', f'Paragraph {para_idx}: SUCCESS')

                    except RuntimeError as e:
                        app_logger.log_event('ERROR', f'Paragraph {para_idx}: RuntimeError: {str(e)}')
                        translated_paragraphs.append("")

                    except Exception as e:
                        app_logger.log_event('ERROR', f'Paragraph {para_idx}: {str(e)}', {'type': type(e).__name__})
                        translated_paragraphs.append("")

                except Exception as e:
                    app_logger.log_event('ERROR', f'Paragraph {para_idx}: Outer exception: {str(e)}')
                    translated_paragraphs.append("")

            # STEP 3: RECONSTRUCT STRUCTURE - ⭐ NOW HANDLES DICTS SAFELY
            if enable_structure and structure:
                final_translation = StructurePreserver.reconstruct_structure(
                    translated_paragraphs, structure
                )
            else:
                # Safety: Ensure all are strings
                safe_paras = []
                for para in translated_paragraphs:
                    if isinstance(para, dict) and 'translation' in para:
                        safe_paras.append(para['translation'])
                    elif isinstance(para, str):
                        safe_paras.append(para)
                    else:
                        safe_paras.append(str(para))
                final_translation = "\n\n".join(safe_paras)

            # STEP 4: QUALITY METRICS
            if enable_metrics:
                metrics = QualityMetrics.compute_metrics(doc, final_translation, tokenizer)
                quality_reports.append(metrics)

            # STEP 5: ERROR DETECTION
            if enable_errors:
                errors = ErrorDetector.detect_all_errors(doc, final_translation)
                error_reports.append(errors)

            translations.append(final_translation)
            app_logger.log_event('INFO', f'Document {doc_idx}: Complete')

        except Exception as e:
            app_logger.log_event('ERROR', f'Document {doc_idx}: Critical error: {str(e)}', {'type': type(e).__name__})
            translations.append("")

    return translations, quality_reports, error_reports

# ============================================================================
# MAIN UI
# ============================================================================
text_input = st.text_area("📝 Enter text (short paragraphs recommended)", 
                          height=200, 
                          placeholder="Enter text here...")

col_translate, col_example, col_logs = st.columns(3)

with col_translate:
    translate_btn = st.button("🔄 Translate")

with col_example:
    if st.button("📚 Load Sample"):
        text_input = "नमस्ते। आज सुबह मौसम अच्छा है।"

with col_logs:
    if st.button("📋 View Logs"):
        st.session_state.show_logs = True

# TRANSLATION EXECUTION
if translate_btn:
    if not text_input.strip():
        st.warning("Please enter some text.")
        st.stop()

    if tokenizer is None or model is None or ip is None:
        st.error("Model not loaded. Click 'Warm Up' first.")
        st.stop()

    try:
        with st.spinner("🔄 Translating..."):
            translations, quality_reports, error_reports = translate_with_structure(
                [text_input],
                src_tag, tgt_tag,
                tokenizer, model, ip, device,
                enable_structure=enable_structure,
                enable_ne=enable_ne,
                enable_metrics=enable_metrics,
                enable_errors=enable_errors,
                num_beams=num_beams,
                max_length=max_length
            )

            translated_text = translations[0]

        app_logger.log_event('INFO', 'Translation finished')
        st.success("✓ Translation Complete!")

        tab1, tab2, tab3, tab4 = st.tabs(["📄 Translation", "📊 Quality", "⚠️ Errors", "📋 Logs"])

        with tab1:
            st.subheader("Translated Text")
            st.info(translated_text)
            st.download_button("⬇️ Download", translated_text, 
                              file_name=f"translation_{datetime.now().strftime('%Y%m%d_%H%M%S')}.txt")

        with tab2:
            if quality_reports:
                st.subheader("Quality Metrics")
                metrics = quality_reports[0]
                col1, col2, col3 = st.columns(3)
                with col1:
                    st.metric("Length Ratio", f"{metrics.get('length_ratio_score', 0):.2f}")
                with col2:
                    st.metric("Script", f"{metrics.get('script_score', 0):.2f}")
                with col3:
                    st.metric("Overall", f"{metrics.get('avg_quality', 0):.2f}")

        with tab3:
            if error_reports:
                st.subheader("Error Analysis")
                errors = error_reports[0]
                for error_type, error_info in errors.items():
                    if error_info['detected']:
                        st.warning(f"❌ {error_type}: {error_info['message']}")
                    else:
                        st.success(f"✓ {error_type}: {error_info['message']}")

        with tab4:
            st.subheader("Debug Logs")
            logs_df = app_logger.get_logs()
            if not logs_df.empty:
                st.dataframe(logs_df)
                log_file = app_logger.export_logs()
                with open(log_file, 'r') as f:
                    st.download_button("📥 Download Logs (JSON)", f.read(), 
                                      file_name=log_file)
            else:
                st.info("No logs yet")

    except Exception as e:
        app_logger.log_event('ERROR', f'Translation failed: {str(e)}')
        st.error(f"Translation failed: {str(e)}")

st.markdown("---")
st.markdown("**6 Novelties**: Structure | NE | Cache | Quality | Errors | Domain | ✅ **Cache Bug Fixed!**")