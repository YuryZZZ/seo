# 04 — Agentic Commerce & Web Sales Updates (2026)

In 2026, web sales shifted into the **era of agentic commerce**: AI assistants now discover, compare, and (via open protocols) transact across merchant catalogs on behalf of buyers.

## 1. Google Shopping & Merchant Center
- **Universal Commerce Protocol (UCP):** Open standard creating a common language across Search, Gemini, Maps, merchants, and payment providers for discovery, checkout, and post-purchase support.
- **Universal Cart:** Enables multi-brand checkout directly within Google surfaces using fast payments like Google Pay.
- **Business Agent:** Virtual sales associates integrated on Google Search and expanded into **YouTube ads (beta)**, letting shoppers ask product/fit/material questions natively before checkout.
- **New Merchant Center AI & Feed Attributes:**
  - Conversational context attributes (common Q&As, compatible accessories, sizing specifics, product substitutes).
  - Granular logistics: `handling_cutoff_time`, `minimum_order_value`.
  - Loyalty perks: `loyalty_program_label`, `loyalty_tier_label`.
  - Multimodal media: optional `video_link`; **minimum image resolution raised to `500x500` pixels** across all categories.
  - **AI performance metrics** (share of voice & visibility inside AI search surfaces) available in major markets (US, CA, AU, UK).

## 2. OpenAI (ChatGPT Shopping) & Shopify
- **Pivot from standalone Instant Checkout to Discovery + Merchant Checkout:** After real-world tests showed lower conversion and friction around inventory, loyalty, and customer data ownership, OpenAI phased out standalone in-chat instant checkout as the default path. The ecosystem standardized on:
  - **Discovery in chat:** Conversational comparison and visual carousels.
  - **Checkout on merchant store:** Completed in-app browser (mobile) or new tab (web), preserving brand identity and customer data.
- **Shopify Catalog / Agentic Storefronts:** Eligible Shopify stores are automatically syndicated into ChatGPT's discovery engine with zero custom setup — shifting optimization toward **semantic product data richness** (descriptions, attributes, structured reviews).
- **ChatGPT Ads for Shopify:** Free-to-install Shopify App Store integration offering self-serve campaign management, bulk spreadsheet uploads, prompt-driven ad copy, review-status tracking, and visual features like virtual try-ons.

## 3. Stripe & OpenAI: Agentic Commerce Protocol (ACP)
- **Open-source standard (Apache 2.0):** Machine-readable blueprint for AI agents to interact with product catalogs, carts, and checkout flows.
- **Shared Payment Tokens (SPTs):** Programmable, merchant-scoped, timed, amount-limited payment tokens backed by Stripe Radar — letting AI agents pay without exposing raw card credentials.

## 4. Amazon & PayPal
- **Amazon Rufus → Alexa for Shopping (`2026-05-13`):** Rebranded and merged Rufus into Alexa+ architecture across mobile, desktop, and Echo.
  - **"Buy for Me":** Searches beyond Amazon's marketplace, compares external options, tracks 365-day price history, auto-reorders, and autonomously completes checkouts on third-party merchant sites using stored user details.
- **PayPal:** Positioned inside the AI discovery layer (e.g., partnering with Perplexity) and aligned around tokenized, frictionless programmatic checkout.

## Sources
- Google Blog / Merchant Center docs: https://blog.google/ & https://support.google.com/merchants/
- Stripe ACP documentation: https://stripe.com/
- About Amazon: https://www.aboutamazon.com/
- Digital Commerce 360 / Search Engine Land
