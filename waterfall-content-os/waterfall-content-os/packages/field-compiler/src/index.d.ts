import type { FieldDefinition } from '@waterfall/shared-types';
export declare class FieldCompiler {
    static parseJsonList(input: any): string[];
    static compileFields(rawRows: any[]): FieldDefinition[];
    static getExecutionOrder(fields: FieldDefinition[]): string[];
}
