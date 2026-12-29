import type { ValidationRuleRow } from '@waterfall/shared-types';
export declare function normaliseToString(raw: unknown): string;
export declare function tryParseJsonLenient(raw: unknown): any;
export declare function wordCount(text: string): number;
export declare function validateOutput(raw: unknown, rules: ValidationRuleRow[]): void;
