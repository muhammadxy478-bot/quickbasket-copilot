# Spec: Help center knowledge base

- Feature: 04 Help center knowledge base
- Status: checked
<!-- Draft = being written. Checked = you checked it against the brief. Done = merged. -->

> A spec says WHAT and WHY. Do not write code, file names or libraries here.

## 1. Goal
Customers need accurate answers from QuickBasket's help center without relying on staff-only policies or guesses. The support team needs the help articles to be searchable, traceable to their source, and refreshable when the articles change.

## 2. User stories
- As a customer, I want to find the help article that answers my question, so that I can get reliable QuickBasket information.
- As a customer, I want the answer to show its article and section, so that I can see where the information came from.
- As a support team member, I want to rebuild the searchable help center from the current articles, so that searches use up-to-date information without duplicate entries.

## 3. Rules
- K1: Help answers use only the Markdown help-center articles. Each article has a title and sections; staff policy material and other data are not alternative sources for customer help answers.
- K2: Split articles at section headings. Split any section longer than 800 characters into smaller chunks of at most 800 characters with a small overlap. Keep each chunk's article name, article title, section heading, and readable source label.
- K3: Embed every chunk with the configured embedding model. Embed searches with that same model and configured vector dimension.
- K4: Store chunks and their embeddings in the configured Qdrant collection. Use the cloud service when a cloud address is configured; otherwise use the configured local folder.
- K5: Rebuilding replaces the existing collection contents and stores the current chunks. Report page and chunk totals; repeating a rebuild must not add duplicates or change the totals.
- K6: A search returns at most the three highest-scoring chunks, ordered best first. Each result includes its text, source, article name, and score.
- K7: Apply the configured minimum score. If the best result is below the cutoff, return “not found” with no weak results.
- K8: If the help center cannot be reached, return a clear error with no search results and do not crash.

## 4. Acceptance criteria
- K1-a: Given the real article “Refund time limits” has a “Fresh items” section stating that fresh items can be reported within 1 day of delivery, when the help center is built, then this article and section are available as customer-help content and staff-only policy material is not used as a substitute source.
- K2-a: Given the real “Refund time limits” article has an “Electronics” section beginning “Kettles, irons, blenders, bulbs and power banks,” when it is split, then its chunk retains the article name, title, section heading, and source label, and its text is no longer than 800 characters.
- K2-b: Given a test passage based on that real “Electronics” section is extended to 801 characters, when it is split, then it produces multiple chunks, each at most 800 characters, with a small shared overlap and the same source metadata.
- K3-a: Given the configured model is gemini-embedding-001 with dimension 768, and the “Fresh items” passage is in the index, when that passage is indexed and a search asks “Can I report damaged milk?”, then both use the same configured model and produce vectors of 768 dimensions.
- K4-a: Given the real “Delivery fee” section says delivery costs Rs 150 and is free when items cost Rs 5,000 or more, when the configured cloud address is present, then its chunk and embedding are stored in the configured cloud collection.
- K4-b: Given the same “Delivery fee” section and an empty cloud address, when the index is built, then its chunk and embedding are stored in the configured local collection folder.
- K5-a: Given the current help center has 20 articles and 53 sections, including “Refund time limits” → “Fresh items,” when the index is rebuilt twice, then each rebuild reports 20 pages and 53 chunks and the collection still contains exactly 53 chunks.
- K6-a: Given the real “Delivery times and fees” article says delivery runs from 9:00 AM to 9:00 PM and costs Rs 150 (free at Rs 5,000), when a customer searches “How much is delivery and when is it free?”, then at most 3 results are returned, best first, with the “Delivery times and fees › Delivery fee” result ranked first and every result includes its text, source, article name, and score.
- K7-a: Given the real “Fresh items” passage is indexed and the minimum score is 0.6, when a search has a best score of 0.59, then the result says “not found” and contains no chunks.
- K8-a: Given the real “Fresh items” passage is indexed, when the Qdrant service becomes unreachable during a search, then the search returns no results with a clear error and the calling customer flow continues without a crash.

## 5. Edge cases
- An article has a title but no section headings: keep it searchable and retain the article title as its source context.
- An article or section is empty: skip empty text rather than storing an empty chunk.
- The current articles are all under 800 characters per section (the longest heading and section together is 223 characters), so use a longer test passage based on genuine help content to exercise the size limit and overlap.
- No result meets the cutoff: do not return low-scoring chunks as fallback results.
- Qdrant is unavailable during indexing or search: report the failure clearly; do not report a successful search or an empty result as if it were a valid match.

## 6. Not included
- Generating customer-facing answers or handling customer conversations.
- Searching staff policies, orders, products, or customer records as help-center sources.
- Keyword/hybrid search, uploading articles through the website, or changing the help-center content.

## 7. Questions and client answers
| Question | Client's answer |
|---|---|
| None. | No clarification needed for K1–K8. |

## 8. Change log
- v1 (2026-12-22): first version based on Phase 2 rules K1–K8 and the current help-center content.
