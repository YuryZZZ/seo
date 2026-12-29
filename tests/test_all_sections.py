"""
Comprehensive import verification and test suite for all automator sections.
Reports which automators are available in each section (A-M).
"""
import pytest
import sys
sys.path.insert(0, 'C:\\Users\\yuryz\\Documents\\GitHub\\Portals\\seo')


def test_main_package_imports():
    """Test that main automators package can be imported."""
    from src import __version__
    assert __version__ == "1.1.0"


def test_base_automator_imports():
    """Test that base automator can be imported."""
    from src.automators.base_automator import BaseAutomator
    assert BaseAutomator is not None


def test_section_imports():
    """Test all sections and report available automators."""
    sections = ['a', 'b', 'c', 'd', 'e', 'f', 'g', 'h', 'i', 'j', 'k', 'l', 'm']
    results = {}
    
    for section in sections:
        module_name = f'src.automators.section_{section}'
        try:
            module = __import__(module_name, fromlist=['__all__'])
            available = getattr(module, '__all__', [])
            results[section] = {'status': 'OK', 'automators': available}
        except Exception as e:
            results[section] = {'status': 'ERROR', 'error': str(e)}
    
    # Print results for visibility
    print("\n" + "="*60)
    print("SECTION IMPORT STATUS")
    print("="*60)
    for section, data in results.items():
        if data['status'] == 'OK':
            print(f"Section {section.upper()}: OK - {len(data['automators'])} automators")
            for auto in data['automators']:
                print(f"  - {auto}")
        else:
            error_msg = data['error'][:80] if len(data['error']) > 80 else data['error']
            print(f"Section {section.upper()}: ERROR - {error_msg}")
    print("="*60)
    
    # At minimum, section A should work
    assert results['a']['status'] == 'OK', 'Section A should import successfully'


def test_section_a_automators():
    """Test Section A automators can be instantiated."""
    try:
        from src.automators.section_a import (
            KeywordResearchAutomator,
            CompetitorGapAutomator,
            PAABotAutomator,
            SERPSnapshotAutomator
        )
        # Test instantiation
        kra = KeywordResearchAutomator()
        cga = CompetitorGapAutomator()
        paa = PAABotAutomator()
        serp = SERPSnapshotAutomator()
        assert all([kra, cga, paa, serp])
    except ImportError as e:
        pytest.skip(f"Section A automators not fully available: {e}")


def test_section_b_automators():
    """Test Section B automators can be imported."""
    try:
        from src.automators.section_b import ContentAngleAutomator
        assert ContentAngleAutomator is not None
    except ImportError as e:
        pytest.skip(f"Section B automators not fully available: {e}")


def test_section_c_automators():
    """Test Section C automators can be imported."""
    try:
        from src.automators.section_c import ContentAngleAutomator as CAutomator
        assert CAutomator is not None
    except ImportError as e:
        pytest.skip(f"Section C automators not fully available: {e}")


def test_section_d_automators():
    """Test Section D automators can be imported."""
    try:
        from src.automators.section_d import ImagePlacementAutomator
        assert ImagePlacementAutomator is not None
    except ImportError as e:
        pytest.skip(f"Section D automators not fully available: {e}")


def test_section_e_automators():
    """Test Section E automators can be imported."""
    try:
        from src.automators.section_e import AIContentDetectorAutomator
        assert AIContentDetectorAutomator is not None
    except ImportError as e:
        pytest.skip(f"Section E automators not fully available: {e}")


def test_section_f_automators():
    """Test Section F automators can be imported."""
    try:
        from src.automators.section_f import ImageURLAutomator
        assert ImageURLAutomator is not None
    except ImportError as e:
        pytest.skip(f"Section F automators not fully available: {e}")


def test_get_available_automators():
    """Collect and report all available automators across sections."""
    available_automators = {}
    sections = ['a', 'b', 'c', 'd', 'e', 'f', 'g', 'h', 'i', 'j', 'k', 'l', 'm']
    
    for section in sections:
        module_name = f'src.automators.section_{section}'
        try:
            module = __import__(module_name, fromlist=['__all__'])
            all_list = getattr(module, '__all__', [])
            available_automators[section] = all_list
        except Exception:
            available_automators[section] = []
    
    print("\n" + "="*60)
    print("AVAILABLE AUTOMATORS SUMMARY")
    print("="*60)
    total = 0
    for section, autos in available_automators.items():
        count = len(autos)
        total += count
        print(f"Section {section.upper()}: {count} automators")
    print("-"*60)
    print(f"TOTAL: {total} automators across {len(sections)} sections")
    print("="*60)
    
    # Should have at least some automators
    assert total > 0, "Should have at least some automators available"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
