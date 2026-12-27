# Editorial workflow

This document describes how storyboards are prepared before rendering. These steps are carried out by the creator with an AI assistant; they are not automated API calls in this repository.

## 1. Choose and verify a topic

Run `python next_topic.py`. To add topics, append entries to `topics.json` with a unique id, a title, the classical source, a quotation, and status pending.

Verify the quotation against the original classical text before writing the narration.

## 2. Write the Chinese storyboard

Aim for a video of roughly 45–60 seconds, structured as:

1. An opening hook within the first few seconds.
2. The original quotation.
3. A plain-language explanation connected to everyday life.
4. A closing question that invites viewers to respond.

Save the result as `episodes/epNN/storyboard.json`, following `examples/ep20/storyboard.json`.

## 3. Prepare illustrations

Create 4–5 vertical 9:16 ink-wash illustrations without text in the image. Check each image for unwanted lettering. Choose a cover image that reflects the episode's subject, and vary the visual elements between consecutive episodes.

## 4. Prepare the English edition

Adapt the script into natural spoken English rather than translating word for word. Save it as `episodes/epNN/en/storyboard.json`, set language to en, and reuse the Chinese illustrations through `../assets/`. Add zh to quotation lines to display the classical Chinese above the translation.

## 5. Render and review

- Render both editions with `build_bilingual.py`.
- Check `build_report.json` and extract a few frames to inspect subtitles and transitions.
- Run `validate_copy.py` on both storyboards.
- Review the video, cover, and publishing copy before publishing.
- Include music attribution and enable the platform's AI-generated content disclosure where required.

## Prompt template

> Write a short vertical-video storyboard about the following classical passage: [quotation and source]. Verify the source, open with a question, explain the passage in everyday language, and end with a question for viewers. Return JSON matching the example storyboard. Then write a natural English adaptation that uses the same scenes, and describe one text-free ink-wash illustration for each scene.
