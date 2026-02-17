# Patient-Specific MedGraphRAG

## Overview

This project investigates whether **patient-specific medical knowledge graphs** can be constructed from existing clinical datasets (e.g., **MIMIC-IV-Ext-CEKG**) to extend **MedGraphRAG**, reducing diagnostic bias, mitigating hallucinations, and enabling discovery of underrepresented clinical relationships.

Rather than relying solely on static, generic medical knowledge graphs, this work grounds retrieval and reasoning in **individual patient context**, improving safety, explainability, and clinical relevance.

![Overview of Medical GraphRAG](medgraphrag_overview.png)

---

## Motivation

Large Language Models (LLMs) used in medical question answering are prone to hallucinations. While Retrieval-Augmented Generation (RAG) improves factual grounding, it does not fully address **contextual misalignment** or **structural bias** in existing medical knowledge graphs.

### Key Limitations in Current MedGraphRAG

#### 1. Misleading Retrieval Despite Correct Sources

RAG systems may retrieve factually correct but **clinically inappropriate** information due to text similarity rather than patient context.

**Example:**

> *“What is the recommended treatment for a patient with atrial fibrillation?”*

MedGraphRAG may retrieve:

* Guidelines for patients **without kidney disease**, or
* Guidelines for patients **with chronic kidney disease (CKD)**

without understanding which applies to the specific patient.

---

#### 2. Limited Explainability

MedGraphRAG retrieves evidence and produces an answer with cited sources, but:

* It does not expose **how competing evidence was evaluated**
* It does not explain **why one treatment was preferred over another**

**Example:**

> MedGraphRAG recommends *Medication A* instead of *Medication B*
> → The reasoning process and discarded alternatives are not transparent.

---

#### 3. Structural and Relationship Bias

Current medical knowledge graphs:

* Encode **predefined, dominant clinical relationships**
* Underrepresent or omit **clinically relevant but less emphasized correlations**
* Are limited to **retrieval and recombination** of existing knowledge

As a result, MedGraphRAG struggles to identify **novel or underrepresented associations**.

---

## Updated Research Question (2026)

> **Can MedGraphRAG be extended with patient-specific medical data to identify underrepresented or missing clinical correlations (e.g., atrial fibrillation and kidney disease) that are not explicitly encoded in existing medical knowledge graphs, thereby reducing bias and enabling data-driven medical discoveries?**

---

## Proposed Solution

### Patient-Specific Medical Knowledge Graphs

This project proposes augmenting MedGraphRAG with a **patient-specific medical knowledge graph** that constrains retrieval and reasoning to what is clinically appropriate for an individual patient.

The patient graph encodes:

* Diagnoses (e.g., atrial fibrillation)
* Clinical states (e.g., CKD stage)
* Risk factors (e.g., bleeding risk)
* Allergies
* Current medications
* Other relevant patient attributes

---

## How the Proposed System Addresses Current Limitations

### Solution 1: Reducing Misleading Retrieval

Patient-specific constraints restrict the search space:

* Retrieved sources that conflict with patient attributes (e.g., CKD stage, pregnancy status, allergies) are **down-weighted or discarded**
* Retrieval becomes **context-aware**, not purely similarity-based

---

### Solution 2: Improving Explainability

Patient-specific graphs naturally enable:

* **Traceable reasoning paths**
* Explicit representation of how patient attributes influence source selection
* Additional reasoning steps within MedGraphRAG that clarify *why* certain evidence was prioritized

---

### Solution 3: Enabling Discovery of Underrepresented Relationships

By grounding graphs in real patient data:

* Associations not explicitly encoded in existing medical graphs can emerge
* Structural bias from predefined ontologies is reduced
* The system can surface **underemphasized or novel clinical correlations**

---

## System Comparison

### Original MedGraphRAG Pipeline

1. LLM interprets the query
2. System retrieves similar text chunks (guidelines, papers, etc.)
3. Retrieved content is organized into a **general medical graph**

   * Diseases
   * Symptoms
   * Guidelines
4. Graph is not tailored to individual patients

---

### Proposed Patient-Specific MedGraphRAG Pipeline

1. LLM interprets the query
2. System retrieves similar text chunks
3. Retrieved content is organized into a **patient-specific medical graph**, including:

   * Atrial fibrillation status
   * Kidney function
   * Allergies
   * Bleeding risk
   * Current medications
4. Retrieval and generation are constrained by patient context, enabling personalized and explainable responses

---

## Goals and Impact

* Reduce diagnostic and retrieval bias in medical RAG systems
* Improve transparency and traceability of clinical reasoning
* Enable discovery of underrepresented or missing clinical relationships
* Advance safer, more reliable, and data-driven medical AI systems

---

## Datasets

* **MIMIC-IV-Ext-CEKG** (primary example dataset)
* Other structured or semi-structured clinical datasets may be explored

---

## Status

🚧 Research and development in progress
📅 Thesis direction updated: **January 4, 2026**
