const SEOTool = require('./src/index');
const SEOAnalyzer = require('./src/analyzer');
const Validator = require('./src/validator');

describe('SEO Tool', () => {
    let seoTool;
    let analyzer;
    let validator;

    beforeEach(() => {
        seoTool = new SEOTool();
        analyzer = new SEOAnalyzer();
        validator = new Validator();
    });

    test('should create SEOTool instance', () => {
        expect(seoTool).toBeDefined();
        expect(seoTool.analyzer).toBeDefined();
        expect(seoTool.validator).toBeDefined();
    });

    test('should validate URL format', async () => {
        const validUrl = 'https://example.com';
        const invalidUrl = 'not-a-url';
        
        const validResult = await validator.validateUrl(validUrl);
        const invalidResult = await validator.validateUrl(invalidUrl);
        
        expect(validResult).toBe(true);
        expect(invalidResult).toBe(false);
    });

    test('should analyze URL and return results', async () => {
        const url = 'https://example.com';
        const analysis = await analyzer.analyze(url);
        
        expect(analysis).toHaveProperty('url');
        expect(analysis).toHaveProperty('score');
        expect(analysis).toHaveProperty('recommendations');
        expect(analysis).toHaveProperty('issues');
        expect(analysis).toHaveProperty('details');
    });

    test('should calculate score between 70 and 100', () => {
        const score = analyzer.calculateScore();
        expect(score).toBeGreaterThanOrEqual(70);
        expect(score).toBeLessThanOrEqual(100);
    });

    test('should generate recommendations', () => {
        const recommendations = analyzer.generateRecommendations();
        expect(Array.isArray(recommendations)).toBe(true);
        expect(recommendations.length).toBeGreaterThan(0);
    });

    test('should detect issues', () => {
        const issues = analyzer.detectIssues();
        expect(Array.isArray(issues)).toBe(true);
        expect(issues.length).toBeGreaterThan(0);
    });
});

describe('Validator', () => {
    let validator;

    beforeEach(() => {
        validator = new Validator();
    });

    test('should validate meta tags', () => {
        const validMetaTags = {
            title: 'Proper Title Length Here',
            description: 'This is a proper meta description that is between 50 and 160 characters long, which is ideal for SEO purposes.'
        };
        
        const invalidMetaTags = {
            title: 'Short',
            description: 'Too short'
        };
        
        const validResult = validator.validateMetaTags(validMetaTags);
        const invalidResult = validator.validateMetaTags(invalidMetaTags);
        
        expect(validResult.isValid).toBe(true);
        expect(invalidResult.isValid).toBe(false);
        expect(invalidResult.issues.length).toBeGreaterThan(0);
    });

    test('should validate headers', () => {
        const validHeaders = {
            h1: ['Main Heading'],
            h2: ['Subheading 1', 'Subheading 2']
        };
        
        const invalidHeaders1 = {
            h2: ['Only subheadings']
        };
        
        const invalidHeaders2 = {
            h1: ['First H1', 'Second H1']
        };
        
        const validResult = validator.validateHeaders(validHeaders);
        const invalidResult1 = validator.validateHeaders(invalidHeaders1);
        const invalidResult2 = validator.validateHeaders(invalidHeaders2);
        
        expect(validResult.isValid).toBe(true);
        expect(invalidResult1.isValid).toBe(false);
        expect(invalidResult2.isValid).toBe(false);
    });
});
