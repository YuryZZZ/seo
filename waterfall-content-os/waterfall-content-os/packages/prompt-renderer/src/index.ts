import nunjucks from 'nunjucks';

nunjucks.configure({ autoescape: false });

export function renderTemplate(template: string, context: Record<string, unknown>): string {
  return nunjucks.renderString(template, context);
}
