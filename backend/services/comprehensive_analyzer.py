import os
from PIL import Image
import numpy as np
import config
from models.ensemble_detector import predict_ensemble
from models.frequency_analyzer import analyze_frequency_domain
from models.face_analyzer import analyze_face
from models.metadata_analyzer import analyze_metadata


def analyze_image_comprehensive(image_path):
    """
    Comprehensive image analysis using all detection methods.
    
    Args:
        image_path: Path to the image file
    
    Returns:
        dict: Complete analysis results with scores and breakdown
    """
    try:
        # Load image once for reuse
        image = Image.open(image_path).convert('RGB')
        
        results = {
            'neural_network': None,
            'frequency_domain': None,
            'facial_analysis': None,
            'metadata_forensics': None,
            'final_score': 0.0,
            'risk_level': 'Unknown',
            'confidence': 0.0
        }
        
        # 1. Neural Network Ensemble
        if config.NEURAL_ENSEMBLE_ENABLED:
            try:
                neural_result = predict_ensemble(image)
                results['neural_network'] = neural_result
            except Exception as e:
                print(f"Neural network analysis failed: {e}")
                results['neural_network'] = {'score': 0.5, 'error': str(e)}
        
        # 2. Frequency Domain Analysis
        if config.FREQUENCY_ANALYSIS_ENABLED:
            try:
                freq_result = analyze_frequency_domain(image)
                results['frequency_domain'] = freq_result
            except Exception as e:
                print(f"Frequency analysis failed: {e}")
                results['frequency_domain'] = {'score': 0.5, 'error': str(e)}
        
        # 3. Facial Analysis
        if config.FACE_ANALYSIS_ENABLED:
            try:
                face_result = analyze_face(image)
                results['facial_analysis'] = face_result
            except Exception as e:
                print(f"Face analysis failed: {e}")
                results['facial_analysis'] = {'score': 0.5, 'face_detected': False, 'error': str(e)}
        
        # 4. Metadata Analysis
        if config.METADATA_ANALYSIS_ENABLED:
            try:
                metadata_result = analyze_metadata(image_path)
                results['metadata_forensics'] = metadata_result
            except Exception as e:
                print(f"Metadata analysis failed: {e}")
                results['metadata_forensics'] = {'score': 0.5, 'error': str(e)}
        
        # Calculate final weighted score with AGGRESSIVE dynamic weighting
        final_score, confidence = calculate_final_score(results)
        
        results['final_score'] = final_score
        results['confidence'] = confidence
        results['risk_level'] = determine_risk_level(final_score)
        
        return results
    
    except Exception as e:
        import traceback
        traceback.print_exc()
        return {'error': str(e)}


def calculate_final_score(results):
    """
    Calculate final score using AGGRESSIVE weighted ensemble with dynamic boosting.
    Heavily favors neural networks when they show high confidence.
    """
    scores = []
    weights = []
    
    # Base weights from config
    base_weights = config.ENSEMBLE_WEIGHTS.copy()
    
    # Get neural network results
    neural = results.get('neural_network')
    frequency = results.get('frequency_domain')
    face = results.get('facial_analysis')
    metadata = results.get('metadata_forensics')
    
    # AGGRESSIVE NEURAL BOOST CONDITIONS
    neural_boost = 1.0
    if neural and 'score' in neural:
        # Get neural score and confidence
        neural_score = neural.get('score', 0.5)
        neural_conf = neural.get('confidence', 0.0)
        agreement = neural.get('model_agreement', 'disagreement')
        
        # SUPER AGGRESSIVE: 2.5x boost for near-certain predictions with unanimous agreement
        if neural_conf > 0.95 and agreement == 'unanimous':
            neural_boost = config.NEURAL_CONFIDENCE_BOOST  # 2.5x
        # AGGRESSIVE: 2.0x boost for very high confidence with strong agreement
        elif neural_conf > 0.93 and agreement in ['unanimous', 'strong_agreement']:
            neural_boost = config.NEURAL_HIGH_CONFIDENCE_BOOST  # 2.0x
        # MODERATE: 1.7x boost for high confidence
        elif neural_conf > 0.90:
            neural_boost = config.NEURAL_MEDIUM_BOOST  # 1.7x
    
    # Check if multiple methods agree (adds 1.4x boost)
    agreement_count = 0
    if neural and frequency:
        if abs(neural.get('score', 0.5) - frequency.get('score', 0.5)) < 0.15:
            agreement_count += 1
    if neural and face and face.get('face_detected'):
        if abs(neural.get('score', 0.5) - face.get('score', 0.5)) < 0.15:
            agreement_count += 1
    if neural and metadata:
        if abs(neural.get('score', 0.5) - metadata.get('score', 0.5)) < 0.15:
            agreement_count += 1
    
    agreement_boost = config.AGREEMENT_BOOST if agreement_count >= 2 else 1.0  # 1.4x if 2+ methods agree
    
    # Apply AGGRESSIVE dynamic weights
    if config.ENABLE_DYNAMIC_WEIGHTING:
        # Apply neural boost
        base_weights['neural'] *= neural_boost * agreement_boost
        
        # REDISTRIBUTE face weight to neural if no face detected
        if config.FACE_NOT_DETECTED_REDISTRIBUTE:
            if not (face and face.get('face_detected', False)):
                # Give face's weight to neural
                base_weights['neural'] += base_weights['face']
                base_weights['face'] = 0.0
    
    # Normalize weights to sum to 1.0
    total_weight = sum(base_weights.values())
    if total_weight > 0:
        normalized_weights = {k: v/total_weight for k, v in base_weights.items()}
    else:
        normalized_weights = base_weights
    
    # Collect scores and their weights
    if neural and 'score' in neural:
        scores.append(neural['score'])
        weights.append(normalized_weights['neural'])
    
    if frequency and 'score' in frequency:
        scores.append(frequency['score'])
        weights.append(normalized_weights['frequency'])
    
    if face and 'score' in face and face.get('face_detected', False):
        scores.append(face['score'])
        weights.append(normalized_weights['face'])
    
    if metadata and 'score' in metadata:
        scores.append(metadata['score'])
        weights.append(normalized_weights['metadata'])
    
    # Calculate weighted average
    if not scores:
        return 0.5, 0.0
    
    # Normalize weights for actual scores used
    total_weight = sum(weights)
    if total_weight > 0:
        weights = [w / total_weight for w in weights]
    
    final_score = sum(s * w for s, w in zip(scores, weights))
    
    # Calculate confidence based on:
    # 1. Agreement between methods
    # 2. Neural network confidence
    # 3. How extreme the prediction is
    confidence_factors = []
    
    # Factor 1: Agreement (low variance = high confidence)
    if len(scores) > 1:
        score_variance = np.var(scores)
        agreement_confidence = max(0.0, 1.0 - score_variance * 2)
        confidence_factors.append(agreement_confidence)
    
    # Factor 2: Neural confidence
    if neural and 'confidence' in neural:
        confidence_factors.append(neural['confidence'])
    
    # Factor 3: Extremeness of prediction (closer to 0 or 1 = more confident)
    extremeness = 2 * abs(final_score - 0.5)
    confidence_factors.append(extremeness)
    
    # Average confidence
    overall_confidence = np.mean(confidence_factors) if confidence_factors else 0.0
    
    return float(final_score), float(overall_confidence)


def determine_risk_level(score):
    """Determine risk level from score"""
    if score >= config.RISK_THRESHOLDS['high']:
        return "High"
    elif score >= config.RISK_THRESHOLDS['medium']:
        return "Medium"
    else:
        return "Low"
