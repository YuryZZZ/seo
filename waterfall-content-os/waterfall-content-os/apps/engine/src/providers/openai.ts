import OpenAI from 'openai';

const client = new OpenAI({ apiKey: process.env.OPENAI_API_KEY || 'dummy' });
const stubMode = process.env.WATERFALL_STUB_MODE === '1' || (!process.env.OPENAI_API_KEY && !process.env.GOOGLE_API_KEY);

function stubValueFromSchema(schema: any, key = 'value'): any {
  const schemaType = schema?.type;
  if (schemaType === 'object') {
    const result: Record<string, any> = {};
    for (const [propertyKey, propertySchema] of Object.entries(schema?.properties || {})) {
      result[propertyKey] = stubValueFromSchema(propertySchema, propertyKey);
    }
    return result;
  }
  if (schemaType === 'array') {
    return [
      `${key} option one`,
      `${key} option two`,
      `${key} option three`
    ];
  }
  const loweredKey = key.toLowerCase();
  if (loweredKey.includes('slug')) return 'boiler-repair-kensington-london';
  if (loweredKey.includes('title')) return 'Boiler Repair Kensington | 24/7 Local Engineer';
  if (loweredKey.includes('description')) return 'Trusted local boiler repair in Kensington with clear pricing and fast response.';
  if (loweredKey.includes('cta')) return 'Book a trusted Kensington boiler repair visit today.';
  if (loweredKey.includes('report')) {
    return {
      release_recommendation: 'approve',
      strengths: ['Clear positioning', 'Strong local relevance'],
      risks: []
    };
  }
  if (loweredKey.includes('manifest')) {
    return {
      slug: 'boiler-repair-kensington-london',
      publish_ready: true,
      assets: ['hero_image_prompts', 'supporting_image_prompts', 'video_prompts']
    };
  }
  return `Stub ${key}`;
}

function stubText(prompt: string) {
  const lowered = prompt.toLowerCase();
  if (lowered.includes('meta title')) {
    return 'Boiler Repair Kensington | 24/7 Local Engineer';
  }
  if (lowered.includes('meta description')) {
    return '24/7 boiler repair in Kensington with fast diagnostics, clear pricing, and trusted local engineers. Book immediate help today.';
  }
  if (lowered.includes('return only the slug') || lowered.includes('final slug')) {
    return 'boiler-repair-kensington-london';
  }
  if (lowered.includes('hero image alt')) {
    return 'Local engineer completing boiler repair in Kensington home';
  }
  if (lowered.includes('social excerpt')) {
    return 'Fast boiler repair in Kensington with trusted local engineers and clear next steps.';
  }
  if (lowered.includes('call to action')) {
    return 'Book a trusted Kensington boiler repair visit today.';
  }
  if (lowered.includes('json array') || lowered.includes('output json array') || lowered.includes('return a list') || lowered.includes('include at least 5 items')) {
    return JSON.stringify([
      'Trust and proof gap around qualifications, guarantees, and response standards.',
      'Lack of clear local urgency handling and what happens on first contact.',
      'Weak explanation of pricing confidence, process clarity, and aftercare.'
    ]);
  }
  if (lowered.includes('detailed json outline') || lowered.includes('create a detailed json outline')) {
    return JSON.stringify({
      title: 'Local service outline',
      sections: [
        { heading: 'Immediate problem summary', target_words: 250 },
        { heading: 'Common causes and urgent risks', target_words: 500 },
        { heading: 'How the service works', target_words: 700 },
        { heading: 'Why local trust and proof matter', target_words: 500 },
        { heading: 'Coverage, guarantees, and FAQs', target_words: 800 },
        { heading: 'Next steps and booking CTA', target_words: 350 }
      ],
      total_target_words: 3100
    });
  }
  if (lowered.includes('return a json') || lowered.includes('json object') || lowered.includes('"intent"')) {
    if (lowered.includes('schema markup') || lowered.includes('json-ld')) {
      return JSON.stringify({
        '@context': 'https://schema.org',
        '@type': 'Service',
        name: 'Boiler Repair Kensington',
        areaServed: 'Kensington, London'
      });
    }
    if (lowered.includes('quality report')) {
      return JSON.stringify({
        release_recommendation: 'approve',
        strengths: ['Strong service clarity', 'Clear trust cues', 'Usable publish package'],
        risks: []
      });
    }
    if (lowered.includes('publish manifest')) {
      return JSON.stringify({
        slug: 'boiler-repair-kensington-london',
        publish_ready: true,
        assets: ['hero_image_prompts', 'supporting_image_prompts', 'video_prompts']
      });
    }
    return JSON.stringify({
      intent: 'local_service',
      why: 'Stubbed local-first response without provider credentials.'
    });
  }
  if (lowered.includes('output full html') || lowered.includes('full body content') || lowered.includes('>3000 words')) {
    const paragraph = 'This section explains the service process, common customer concerns, proof points, practical next steps, and the trust signals a careful local buyer expects before booking. ';
    const blocks = Array.from({ length: 210 }, () => `<p>${paragraph}</p>`).join('');
    return `<article><h1>Stub local service page</h1>${blocks}</article>`;
  }
  if (lowered.includes('return markdown') || lowered.includes('markdown')) {
    return [
      '## Stub Section',
      '',
      'This is stub markdown content for the local-service workflow.',
      '',
      '- Proof point one',
      '- Proof point two',
      '- Proof point three'
    ].join('\n');
  }
  return `Stub response: ${prompt.slice(0, 160)}`;
}

export async function callGeminiText(args: {
  model: string;
  system: string;
  prompt: string;
  max_output_tokens?: number;
  temperature?: number;
  json_schema?: any;
}): Promise<{ output: string; modelUsed: string }> {
  const apiKey = process.env.GOOGLE_API_KEY;
  if (!apiKey) {
    throw new Error('GOOGLE_API_KEY is not set');
  }

  let geminiModel = 'gemini-2.5-flash';
  if (args.model.startsWith('gpt-4') || args.model.includes('pro') || args.model.includes('o1') || args.model.includes('o3')) {
    geminiModel = 'gemini-2.5-pro';
  }

  const url = `https://generativelanguage.googleapis.com/v1beta/models/${geminiModel}:generateContent?key=${apiKey}`;

  const body: any = {
    contents: [
      {
        role: 'user',
        parts: [{ text: args.prompt }]
      }
    ],
    generationConfig: {
      temperature: args.temperature ?? 0.7,
      maxOutputTokens: args.max_output_tokens ?? 2000,
    }
  };

  if (args.system) {
    body.systemInstruction = {
      parts: [{ text: args.system }]
    };
  }

  if (args.json_schema) {
    body.generationConfig.responseMimeType = 'application/json';
    body.generationConfig.responseSchema = args.json_schema;
  }

  const response = await fetch(url, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json'
    },
    body: JSON.stringify(body)
  });

  if (!response.ok) {
    const errorText = await response.text();
    throw new Error(`Gemini API call failed: ${response.status} ${response.statusText} - ${errorText}`);
  }

  const data = await response.json() as any;
  const output = data.candidates?.[0]?.content?.parts?.[0]?.text ?? '';
  return { output, modelUsed: geminiModel };
}

export async function callOpenAIText(args: {
  model: string;
  model_fallback_chain?: string[];
  system: string;
  prompt: string;
  max_output_tokens?: number;
  temperature?: number;
  safety_identifier?: string;
  json_schema?: any;
  json_schema_name?: string;
}): Promise<{ output: string; modelUsed: string }> {
  const models = Array.from(new Set([args.model, ...(args.model_fallback_chain || [])].filter(Boolean)));
  if (stubMode) {
    if (args.json_schema) {
      return {
        output: JSON.stringify(stubValueFromSchema(args.json_schema, args.json_schema_name || 'structured_output')),
        modelUsed: models[0]
      };
    }
    return { output: stubText(args.prompt), modelUsed: models[0] };
  }

  if (process.env.GOOGLE_API_KEY) {
    try {
      return await callGeminiText({
        model: models[0],
        system: args.system,
        prompt: args.prompt,
        max_output_tokens: args.max_output_tokens,
        temperature: args.temperature,
        json_schema: args.json_schema
      });
    } catch (geminiError) {
      console.error('Gemini error, attempting OpenAI fallback if configured:', geminiError);
      if (!process.env.OPENAI_API_KEY) {
        throw geminiError;
      }
    }
  }

  let lastError: unknown = null;
  for (const model of models) {
    try {
      const resp = await client.responses.create({
        model,
        input: [
          { role: 'system', content: args.system },
          { role: 'user', content: args.prompt }
        ],
        ...(args.json_schema
          ? {
              text: {
                format: {
                  type: 'json_schema',
                  name: args.json_schema_name || 'structured_output',
                  strict: true,
                  schema: args.json_schema
                }
              }
            }
          : {}),
        max_output_tokens: args.max_output_tokens ?? 2000,
        temperature: args.temperature ?? 0.7,
        ...(args.safety_identifier ? { safety_identifier: args.safety_identifier } : {})
      } as any);
      return { output: (resp as any).output_text ?? '', modelUsed: model };
    } catch (error) {
      lastError = error;
      if (args.json_schema) {
        try {
          const fallback = await client.responses.create({
            model,
            input: [
              { role: 'system', content: args.system },
              { role: 'user', content: `${args.prompt}\nReturn valid JSON only.` }
            ],
            max_output_tokens: args.max_output_tokens ?? 2000,
            temperature: args.temperature ?? 0.7,
            ...(args.safety_identifier ? { safety_identifier: args.safety_identifier } : {})
          } as any);
          return { output: (fallback as any).output_text ?? '', modelUsed: model };
        } catch (fallbackError) {
          lastError = fallbackError;
        }
      }
    }
  }
  throw lastError;
}


export async function callOpenAIImage(args: {
  model: string;
  prompt: string;
  size?: '1024x1024' | '1024x1792' | '1792x1024';
  quality?: 'low' | 'medium' | 'high' | 'standard';
  background?: 'transparent' | 'opaque' | 'auto';
}): Promise<{ url?: string; b64_json?: string }> {
  if (stubMode) {
    return { url: 'https://example.com/stub-image.webp' };
  }
  const result = await client.images.generate({
    model: args.model,
    prompt: args.prompt,
    size: args.size ?? '1024x1024',
    quality: args.quality as any,
    background: args.background as any
  } as any);
  const first = (result as any).data?.[0];
  return { url: first?.url, b64_json: first?.b64_json };
}
