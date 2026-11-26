# Projeto Aplicado I — Schulz S.A. (Entregas AV 01 a AV 04)

Sistema construído para a **Schulz S.A.** na disciplina de **Projeto Aplicado I** (UniSENAI), reunindo a limpeza e padronização de dados, o banco relacional, as regras de validação metrológica, a emissão de certificados de calibração e o executável para Windows.

## Organização das Entregas

- **Projeto_AV01/** — Levantamento de requisitos e diretrizes de saneamento/padronização de planilhas.
- **Projeto_AV02/** — Estrutura e implementação do banco SQLite (`tecnicos`, `equipamentos` e `medicoes`).
- **Projeto_AV03/** — Lógica em Programação Orientada a Objetos (POO) e conferência metrológica.
- **Raiz do repositório (AV 04)** — MVP consolidado com ingestão de dados e emissão de certificados (`07_gerador_certificado.py`), manual técnico e operacional (`08_mvp_final_manual.md`), scripts e especificações de compilação (`build_exe`, `Schulz_Calibracao.spec`).

## Como Rodar o Projeto

### Pelo código em Python
1. Abra a pasta do repositório no VS Code ou em um terminal.
2. Rode o script principal:
   ```bash
   python 07_gerador_certificado.py