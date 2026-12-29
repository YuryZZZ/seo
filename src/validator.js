class Validator {
    constructor() {
        this.urlPattern = /^(https?:\/\/)?([\da-z\.-]+)\.([a-z\.]{2,6})([\/\w \.-]*)*\/?$/;
    }

    async validateUrl(url) {
        if (!url || typeof url !== 'string') {
            return false;
        }

        // Basic URL validation
        if (!this.urlPattern.test(url)) {
            return false;
        }

        // Check if URL is accessible (simulated)
        try {
            // In real implementation, this would make an HTTP request
            return await this.checkUrlAccessibility(url);
        } catch (error) {
            console.error(\URL validation error: \\);
            return false;
        }
    }

    async checkUrlAccessibility(url) {
        // Simulate URL check
        return new Promise((resolve) => {
            setTimeout(() => {
                // For demo purposes, assume all URLs are accessible
                resolve(true);
            }, 100);
        });
    }

    validateMetaTags(metaTags) {
        const issues = [];
        
        if (!metaTags.title || metaTags.title.length < 10 || metaTags.title.length > 60) {
            issues.push('Title should be between 10-60 characters');
        }
        
        if (!metaTags.description || metaTags.description.length < 50 || metaTags.description.length > 160) {
            issues.push('Description should be between 50-160 characters');
        }
        
        return {
            isValid: issues.length === 0,
            issues: issues
        };
    }

    validateHeaders(headers) {
        const issues = [];
        
        if (!headers.h1 || headers.h1.length === 0) {
            issues.push('Missing H1 tag');
        }
        
        if (headers.h1 && headers.h1.length > 1) {
            issues.push('Multiple H1 tags found');
        }
        
        return {
            isValid: issues.length === 0,
            issues: issues
        };
    }
}

module.exports = Validator;
