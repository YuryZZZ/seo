import nunjucks from 'nunjucks';
nunjucks.configure({ autoescape: false });
export function renderTemplate(template, context) {
    return nunjucks.renderString(template, context);
}
