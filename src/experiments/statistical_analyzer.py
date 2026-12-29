"""Statistical Analysis for A/B Tests.

Provides Z-test, p-value calculations, and confidence intervals for A/B test results.
"""

from dataclasses import dataclass
from typing import Dict, Tuple
import math


@dataclass
class StatisticalResult:
    """Statistical Analysis Result for a Variant.
    
    Attributes:
        variant_id: Variant identifier
        impressions: Number of impressions
        conversions: Number of conversions
        conversion_rate: Conversion rate (conversions / impressions)
        confidence_interval: 95% confidence interval as (lower, upper)
        z_score: Z-score for comparison with control
        p_value: P-value for statistical significance
        is_significant: True if p-value < alpha (typically 0.05)
    """
    variant_id: str
    impressions: int
    conversions: int
    conversion_rate: float
    confidence_interval: Tuple[float, float]
    z_score: float
    p_value: float
    is_significant: bool


class StatisticalAnalyzer:
    """Statistical Analyzer for A/B Test Results.
    
    Provides methods for calculating conversion rates, standard errors,
    Z-tests, p-values, and confidence intervals.
    """
    
    @staticmethod
    def calculate_conversion_rate(conversions: int, impressions: int) -> float:
        """Calculate conversion rate.
        
        Args:
            conversions: Number of conversions
            impressions: Number of impressions
            
        Returns:
            Conversion rate (0.0 to 1.0)
        """
        return conversions / impressions if impressions > 0 else 0.0
    
    @staticmethod
    def calculate_standard_error(rate: float, n: int) -> float:
        """Calculate standard error for a proportion.
        
        Args:
            rate: Proportion (0.0 to 1.0)
            n: Sample size
            
        Returns:
            Standard error
        """
        return math.sqrt(rate * (1 - rate) / n) if n > 0 else 0.0
    
    @staticmethod
    def z_test(rate1: float, rate2: float, n1: int, n2: int) -> Tuple[float, float]:
        """Perform Z-test for two proportions.
        
        Args:
            rate1: Conversion rate for variant 1
            rate2: Conversion rate for variant 2
            n1: Sample size for variant 1
            n2: Sample size for variant 2
            
        Returns:
            Tuple of (z_score, p_value)
        """
        se1 = StatisticalAnalyzer.calculate_standard_error(rate1, n1)
        se2 = StatisticalAnalyzer.calculate_standard_error(rate2, n2)
        se_diff = math.sqrt(se1**2 + se2**2)
        if se_diff == 0:
            return 0.0, 1.0
        z = (rate1 - rate2) / se_diff
        # Approximate p-value (two-tailed) using error function
        p = 2 * (1 - 0.5 * (1 + math.erf(abs(z) / math.sqrt(2))))
        return z, p
    
    @staticmethod
    def confidence_interval(rate: float, n: int, confidence: float = 0.95) -> Tuple[float, float]:
        """Calculate confidence interval for a proportion.
        
        Args:
            rate: Proportion (0.0 to 1.0)
            n: Sample size
            confidence: Confidence level (default: 0.95 for 95%)
            
        Returns:
            Tuple of (lower_bound, upper_bound)
        """
        se = StatisticalAnalyzer.calculate_standard_error(rate, n)
        z = 1.96  # 95% confidence (z-score for 0.975 quantile)
        lower = max(0, rate - z * se)
        upper = min(1, rate + z * se)
        return (lower, upper)
    
    def analyze_test(self, test: 'ABTest', control_id: str, alpha: float = 0.05) -> Dict[str, StatisticalResult]:
        """Analyze A/B test results with statistical significance.
        
        Args:
            test: ABTest instance with results
            control_id: Identifier of control variant
            alpha: Significance level (default: 0.05)
            
        Returns:
            Dictionary of variant_id -> StatisticalResult
        """
        results = {}
        test_results = test.get_results()
        
        control = test_results.get(control_id, {})
        control_rate = self.calculate_conversion_rate(
            control.get('conversions', 0),
            control.get('impressions', 1)
        )
        control_n = control.get('impressions', 0)
        
        for variant_id, data in test_results.items():
            rate = self.calculate_conversion_rate(data['conversions'], data['impressions'])
            ci = self.confidence_interval(rate, data['impressions'])
            
            if variant_id != control_id:
                z, p = self.z_test(rate, control_rate, data['impressions'], control_n)
            else:
                z, p = 0.0, 1.0
            
            results[variant_id] = StatisticalResult(
                variant_id=variant_id,
                impressions=data['impressions'],
                conversions=data['conversions'],
                conversion_rate=rate,
                confidence_interval=ci,
                z_score=z,
                p_value=p,
                is_significant=p < alpha
            )
        
        return results
    
    @staticmethod
    def calculate_sample_size(
        baseline_rate: float,
        minimum_detectable_effect: float,
        alpha: float = 0.05,
        power: float = 0.8
    ) -> int:
        """Calculate required sample size per variant.
        
        Args:
            baseline_rate: Baseline conversion rate
            minimum_detectable_effect: Minimum effect size to detect (absolute)
            alpha: Type I error rate (default: 0.05)
            power: Statistical power (default: 0.8)
            
        Returns:
            Required sample size per variant
        """
        # Z-scores for alpha and power
        z_alpha = 1.96  # For alpha=0.05 (two-tailed)
        z_beta = 0.84   # For power=0.8
        
        # Effect size
        effect_rate = baseline_rate + minimum_detectable_effect
        
        # Pooled proportion
        p_pool = (baseline_rate + effect_rate) / 2
        
        # Sample size formula for two proportions
        numerator = (z_alpha * math.sqrt(2 * p_pool * (1 - p_pool)) + 
                    z_beta * math.sqrt(baseline_rate * (1 - baseline_rate) + 
                                      effect_rate * (1 - effect_rate))) ** 2
        denominator = minimum_detectable_effect ** 2
        
        return int(math.ceil(numerator / denominator))
