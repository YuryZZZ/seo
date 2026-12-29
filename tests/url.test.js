const { isValidUrl } = require('./index.js');

describe('URL Validation', () => {
    test('validates correct URLs', () => {
        expect(isValidUrl('https://example.com')).toBe(true);
        expect(isValidUrl('http://localhost:3000')).toBe(true);
        expect(isValidUrl('https://www.google.com/search?q=test')).toBe(true);
    });

    test('rejects invalid URLs', () => {
        expect(isValidUrl('not-a-url')).toBe(false);
        expect(isValidUrl('http://')).toBe(false);
        expect(isValidUrl('')).toBe(false);
    });
});

console.log('Tests completed');
