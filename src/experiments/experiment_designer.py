"""
Experiment Designer for SEO A/B Testing

Creates and manages experiment designs for testing different SEO strategies,
including title variations, content structures, and meta descriptions.
"""

import json
import uuid
from datetime import datetime, timedelta
from typing import Dict, List, Any, Optional, Union
from dataclasses import dataclass, asdict
from enum import Enum
import random


class ExperimentType(Enum):
    """Types of SEO experiments"""
    TITLE_TEST = "title_test"
    META_DESCRIPTION_TEST = "meta_description_test"
    CONTENT_STRUCTURE_TEST = "content_structure_test"
    CALL_TO_ACTION_TEST = "cta_test"
    INTERNAL_LINKING_TEST = "internal_linking_test"
    SCHEMA_MARKUP_TEST = "schema_markup_test"
    IMAGE_OPTIMIZATION_TEST = "image_optimization_test"


class HypothesisType(Enum):
    """Types of statistical hypotheses"""
    SUPERIORITY = "superiority"
    NON_INFERIORITY = "non_inferiority"
    EQUIVALENCE = "equivalence"


@dataclass
class ExperimentVariant:
    """Represents a single variant in an experiment"""
    variant_id: str
    variant_name: str
    parameters: Dict[str, Any]
    weight: float = 1.0
    is_control: bool = False
    
    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class ExperimentDesign:
    """Complete experiment design specification"""
    experiment_id: str
    experiment_name: str
    experiment_type: str
    objective: str
    hypothesis: str
    hypothesis_type: str
    primary_metric: str
    secondary_metrics: List[str]
    variants: List[ExperimentVariant]
    target_sample_size: int
    duration_days: int
    confidence_level: float = 0.95
    power: float = 0.80
    mde: float = 0.10  # Minimum Detectable Effect
    start_date: Optional[str] = None
    end_date: Optional[str] = None
    status: str = "draft"
    targeting_rules: Dict[str, Any] = None
    exclusion_criteria: List[str] = None
    
    def __post_init__(self):
        if self.targeting_rules is None:
            self.targeting_rules = {}
        if self.exclusion_criteria is None:
            self.exclusion_criteria = []
    
    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class ExperimentDesigner:
    """Designs and manages SEO experiments"""
    
    def __init__(self, config_path: Optional[str] = None):
        self.config_path = config_path
        self.experiments = {}
        
        # Default experiment templates
        self.templates = self._load_templates()
    
    def _load_templates(self) -> Dict[str, Dict[str, Any]]:
        """Load default experiment templates"""
        return {
            "title_test": {
                "experiment_type": ExperimentType.TITLE_TEST.value,
                "primary_metric": "ctr",
                "secondary_metrics": ["bounce_rate", "time_on_page", "conversion_rate"],
                "default_variants": 3,
                "target_sample_size": 5000,
                "duration_days": 14,
                "mde": 0.10
            },
            "meta_description_test": {
                "experiment_type": ExperimentType.META_DESCRIPTION_TEST.value,
                "primary_metric": "ctr",
                "secondary_metrics": ["bounce_rate", "pages_per_session"],
                "default_variants": 3,
                "target_sample_size": 3000,
                "duration_days": 14,
                "mde": 0.12
            },
            "content_structure_test": {
                "experiment_type": ExperimentType.CONTENT_STRUCTURE_TEST.value,
                "primary_metric": "time_on_page",
                "secondary_metrics": ["scroll_depth", "engagement_rate", "conversion_rate"],
                "default_variants": 2,
                "target_sample_size": 2000,
                "duration_days": 21,
                "mde": 0.15
            }
        }
    
    def create_experiment(
        self,
        experiment_name: str,
        experiment_type: str,
        objective: str,
        hypothesis: str,
        variants_data: List[Dict[str, Any]],
        target_sample_size: Optional[int] = None,
        duration_days: Optional[int] = None,
        confidence_level: float = 0.95,
        power: float = 0.80,
        mde: Optional[float] = None,
        hypothesis_type: str = "superiority"
    ) -> ExperimentDesign:
        """
        Create a new experiment design
        
        Args:
            experiment_name: Name of the experiment
            experiment_type: Type of experiment (title_test, meta_description_test, etc.)
            objective: Business objective
            hypothesis: Statistical hypothesis
            variants_data: List of variant configurations
            target_sample_size: Target sample size per variant
            duration_days: Experiment duration in days
            confidence_level: Confidence level (default: 0.95)
            power: Statistical power (default: 0.80)
            mde: Minimum detectable effect
            hypothesis_type: Type of hypothesis test
            
        Returns:
            ExperimentDesign object
        """
        # Generate unique experiment ID
        experiment_id = f"exp_{uuid.uuid4().hex[:8]}"
        
        # Use template defaults if not specified
        template = self.templates.get(experiment_type, {})
        
        if target_sample_size is None:
            target_sample_size = template.get("target_sample_size", 1000)
        
        if duration_days is None:
            duration_days = template.get("duration_days", 14)
        
        if mde is None:
            mde = template.get("mde", 0.10)
        
        # Create variants
        variants = []
        for i, variant_data in enumerate(variants_data):
            is_control = variant_data.get("is_control", i == 0)
            weight = variant_data.get("weight", 1.0)
            
            variant = ExperimentVariant(
                variant_id=f"var_{uuid.uuid4().hex[:6]}",
                variant_name=variant_data["name"],
                parameters=variant_data["parameters"],
                weight=weight,
                is_control=is_control
            )
            variants.append(variant)
        
        # Create experiment design
        design = ExperimentDesign(
            experiment_id=experiment_id,
            experiment_name=experiment_name,
            experiment_type=experiment_type,
            objective=objective,
            hypothesis=hypothesis,
            hypothesis_type=hypothesis_type,
            primary_metric=template.get("primary_metric", "conversion_rate"),
            secondary_metrics=template.get("secondary_metrics", []),
            variants=variants,
            target_sample_size=target_sample_size,
            duration_days=duration_days,
            confidence_level=confidence_level,
            power=power,
            mde=mde,
            start_date=None,
            end_date=None,
            status="draft",
            targeting_rules={},
            exclusion_criteria=[]
        )
        
        # Store experiment
        self.experiments[experiment_id] = design
        
        return design
    
    def calculate_sample_size(
        self,
        baseline_rate: float,
        mde: float,
        confidence_level: float = 0.95,
        power: float = 0.80,
        ratio: float = 1.0
    ) -> int:
        """
        Calculate required sample size for an experiment
        
        Args:
            baseline_rate: Baseline conversion/performance rate
            mde: Minimum detectable effect (as decimal)
            confidence_level: Confidence level (default: 0.95)
            power: Statistical power (default: 0.80)
            ratio: Ratio of treatment to control sample sizes
            
        Returns:
            Required sample size per variant
        """
        from scipy import stats
        import math
        
        # Z-scores for confidence level and power
        alpha = 1 - confidence_level
        beta = 1 - power
        
        z_alpha = stats.norm.ppf(1 - alpha/2)
        z_beta = stats.norm.ppf(power)
        
        # Calculate sample size for control
        p1 = baseline_rate
        p2 = baseline_rate * (1 + mde)
        
        pooled_p = (p1 + p2) / 2
        
        numerator = (z_alpha * math.sqrt(2 * pooled_p * (1 - pooled_p)) + 
                    z_beta * math.sqrt(p1 * (1 - p1) + p2 * (1 - p2))) ** 2
        denominator = (p2 - p1) ** 2
        
        n_per_variant = math.ceil(numerator / denominator)
        
        return n_per_variant
    
    def validate_experiment_design(self, experiment_id: str) -> Dict[str, Any]:
        """
        Validate experiment design for statistical validity
        
        Args:
            experiment_id: ID of experiment to validate
            
        Returns:
            Validation results
        """
        if experiment_id not in self.experiments:
            return {"valid": False, "errors": ["Experiment not found"]}
        
        design = self.experiments[experiment_id]
        errors = []
        warnings = []
        
        # Check for control variant
        control_variants = [v for v in design.variants if v.is_control]
        if len(control_variants) != 1:
            errors.append(f"Experiment must have exactly 1 control variant (found {len(control_variants)})")
        
        # Check variant weights sum to 1
        total_weight = sum(v.weight for v in design.variants)
        if abs(total_weight - 1.0) > 0.01:
            warnings.append(f"Variant weights sum to {total_weight:.2f}, consider normalizing to 1.0")
        
        # Check sample size adequacy
        if design.target_sample_size < 100:
            warnings.append(f"Sample size {design.target_sample_size} may be too small for reliable results")
        
        # Check duration
        if design.duration_days < 7:
            warnings.append(f"Duration of {design.duration_days} days may not capture weekly patterns")
        
        # Validate metrics
        if not design.primary_metric:
            errors.append("Primary metric must be specified")
        
        return {
            "valid": len(errors) == 0,
            "errors": errors,
            "warnings": warnings,
            "design_summary": {
                "experiment_id": design.experiment_id,
                "variants_count": len(design.variants),
                "target_sample_size": design.target_sample_size,
                "duration_days": design.duration_days,
                "mde": design.mde,
                "power": design.power
            }
        }
    
    def generate_randomization_schedule(
        self,
        experiment_id: str,
        total_traffic: int,
        start_date: str
    ) -> Dict[str, List[Dict[str, Any]]]:
        """
        Generate traffic allocation schedule for experiment
        
        Args:
            experiment_id: ID of experiment
            total_traffic: Expected total traffic
            start_date: Start date in YYYY-MM-DD format
            
        Returns:
            Daily allocation schedule
        """
        if experiment_id not in self.experiments:
            raise ValueError(f"Experiment {experiment_id} not found")
        
        design = self.experiments[experiment_id]
        start = datetime.strptime(start_date, "%Y-%m-%d")
        
        schedule = {}
        daily_traffic = total_traffic / design.duration_days
        
        for day in range(design.duration_days):
            date_key = (start + timedelta(days=day)).strftime("%Y-%m-%d")
            
            allocations = []
            for variant in design.variants:
                allocation = {
                    "variant_id": variant.variant_id,
                    "variant_name": variant.variant_name,
                    "allocation_percentage": variant.weight * 100,
                    "expected_traffic": int(daily_traffic * variant.weight)
                }
                allocations.append(allocation)
            
            schedule[date_key] = allocations
        
        return schedule
    
    def save_design(self, experiment_id: str, filepath: str) -> bool:
        """Save experiment design to JSON file"""
        if experiment_id not in self.experiments:
            return False
        
        design = self.experiments[experiment_id]
        design_dict = design.to_dict()
        
        with open(filepath, 'w', encoding='utf-8') as f:
            json.dump(design_dict, f, indent=2, default=str)
        
        return True
    
    def load_design(self, filepath: str) -> ExperimentDesign:
        """Load experiment design from JSON file"""
        with open(filepath, 'r', encoding='utf-8') as f:
            design_dict = json.load(f)
        
        # Convert variants
        variants_data = design_dict.pop('variants', [])
        variants = []
        for v_data in variants_data:
            variant = ExperimentVariant(**v_data)
            variants.append(variant)
        
        design_dict['variants'] = variants
        design = ExperimentDesign(**design_dict)
        
        self.experiments[design.experiment_id] = design
        
        return design
