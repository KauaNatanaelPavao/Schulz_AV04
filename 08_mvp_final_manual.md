# Documentação Técnica Final do MVP e Manual Operacional

**Projeto Aplicado I — Entrega Final (AV 04)**  
**Empresa Parceira:** Schulz S.A.  
**Instituição de Ensino:** UniSENAI — Joinville/SC  
**Unidade Curricular:** Projeto Aplicado I  
**Docentes:** Prof. MSc. Hugo Menezes Barra e Prof. Rodrigo Losina  
**Equipe Executora:** Kauã Natanael Pavão, Martin Ariel Ferreira  
**Repositório Oficial:** `https://github.com/KauaNatanaelPavao/Schulz_AV04`  

---

## 1. Visão Geral e Contextualização do Projeto

O presente documento consolida a arquitetura técnica, os procedimentos de compilação (build), o manual operacional do usuário final, o plano de validação e as conclusões do Produto Mínimo Viável (**MVP**) desenvolvido para o setor de Metrologia da **Schulz S.A.** no âmbito da Entrega 04 (**AV 04**).

Ao longo das quatro etapas da unidade curricular, o problema operacional de ingestão manual de dados de medição, risco de inconsistências em planilhas e emissão descentralizada de certificados de calibração foi estruturado de forma incremental:

* **Entrega 01 (AV 01) — Levantamento de Requisitos e Saneamento:** Mapeamento dos gargalos operacionais do processo de calibração, definição dos requisitos funcionais/não funcionais e formalização das regras de higienização e padronização dos dados brutos oriundos das máquinas de medição por coordenadas (MMC) e instrumentos fabris.
* **Entrega 02 (AV 02) — Modelagem e Banco de Dados Relacional:** Estruturação do modelo entidade-relacionamento e implementação do banco de dados local em **SQLite** (`metrologia_schulz.db`), garantindo integridade referencial entre técnicos, equipamentos e registros de medição.
* **Entrega 03 (AV 03) — Núcleo Orientado a Objetos e Validação Metrológica:** Desenvolvimento da camada de negócios em **Python** utilizando **Programação Orientada a Objetos (POO)**, integrando a persistência no SQLite aos cálculos de desvio, tolerância e critérios de aceitação metrológica.
* **Entrega 04 (AV 04) — Integração Final, Interface e Empacotamento:** Consolidação de todos os módulos em uma aplicação desktop executável para Windows (`Schulz_Calibracao.exe`), dotada de interface gráfica nativa (`Tkinter`), motor de emissão automática de certificados (`APROVADO` / `REPROVADO`) e empacotamento independente de IDE ou terminal para operação direta pelos técnicos da Schulz S.A.

---

## 2. Arquitetura Final Integrada

A solução foi projetada em arquitetura modular em camadas, separando a interface operacional da lógica de saneamento/validação metrológica e da camada de persistência relacional.

### 2.1 Componentes e Responsabilidades

1. **Camada de Ingestão e Saneamento (ETL):**
   * **Arquivo principal:** `07_gerador_certificado.py` (módulo integrado).
   * **Entrada:** Arquivos tabulares em formato `.csv` exportados dos equipamentos de medição (ex.: `entrada_mmc_703_1208.csv`).
   * **Processamento:** Aplica rotinas automatizadas de limpeza conforme as regras da AV 01: remoção de espaços excedentes e caracteres inválidos, tratamento de valores nulos ou malformados, conversão de separadores decimais e padronização de identificadores de instrumentos e técnicos.
   * **Saída:** Gravação transacional nas tabelas normalizadas do banco SQLite.

2. **Camada de Persistência Relacional (SQLite):**
   * **Arquivo de banco:** `metrologia_schulz.db`.
   * **Entidades principais:**
     * `tecnicos`: Cadastro dos técnicos metrologistas responsáveis pela execução e assinatura técnica dos ensaios.
     * `equipamentos`: Registro patrimonial/identificação dos instrumentos calibrados (código/tag, descrição, faixa nominal e tolerâncias aplicáveis).
     * `medicoes`: Histórico dos pontos medidos, valores nominais, valores encontrados, desvios calculados e vínculo relacional com o equipamento e o técnico[cite: 5].

3. **Núcleo POO e Motor de Emissão de Certificados:**
   * Realiza consultas relacionais (`JOIN`) entre `tecnicos`, `equipamentos` e `medicoes` para consolidar cada ordem/ensaio de calibração[cite: 5].
   * Avalia matematicamente os desvios encontrados frente aos limites de tolerância especificados para o equipamento.
   * Determina de forma determinística o veredito final da calibração (**`APROVADO`** quando todas as cotas/medições atendem aos critérios metrológicos; **`REPROVADO`** quando ao menos uma medição excede a tolerância admitida)[cite: 5].
   * Gera e armazena o documento do certificado formatado no diretório de saída (`certificados_emitidos/`).

4. **Camada de Apresentação e Distribuição (`Tkinter` + `PyInstaller`):**
   * Interface gráfica leve e intuitiva desenvolvida com a biblioteca padrão `Tkinter`, eliminando a necessidade de interação via linha de comando.
   * Empacotada em binário executável Windows (`Schulz_Calibracao.exe`), permitindo implantação imediata nas estações de trabalho da metrologia sem instalação prévia de interpretador Python ou bibliotecas externas[cite: 5].

### 2.2 Diagrama de Fluxo Ponta a Ponta

```text
┌─────────────────────────────────────────────────────────────────────────┐
│ 1. ENTRADA DE DADOS (CHÃO DE FÁBRICA / LABORATÓRIO)                     │
│    Planilha / Arquivo CSV bruto (ex.: entrada_mmc_703_1208.csv)         │
└────────────────────────────────────┬────────────────────────────────────┘
                                     │
                                     ▼
┌─────────────────────────────────────────────────────────────────────────┐
│ 2. MÓDULO DE INGESTÃO E SANEAMENTO — ETL (Regras AV 01)                 │
│    • Limpeza de caracteres inválidos e espaços                          │
│    • Tratamento de campos nulos e padronização de tipos numéricos       │
│    • Validação estrutural antes da persistência                         │
└────────────────────────────────────┬────────────────────────────────────┘
                                     │
                                     ▼
┌─────────────────────────────────────────────────────────────────────────┐
│ 3. BANCO DE DADOS RELACIONAL SQLITE (metrologia_schulz.db — AV 02)      │
│    ┌──────────────┐      ┌──────────────────┐      ┌─────────────────┐  │
│    │   tecnicos   │◄────┤     medicoes     ├─────►│  equipamentos   │  │
│    └──────────────┘      └──────────────────┘      └─────────────────┘  │
└────────────────────────────────────┬────────────────────────────────────┘
                                     │
                                     ▼
┌─────────────────────────────────────────────────────────────────────────┐
│ 4. NÚCLEO POO & MOTOR DE EMISSÃO DE CERTIFICADOS (AV 03 / AV 04)        │
│    • Consulta consolidada via SQL JOIN                                  │
│    • Cálculo de erro/desvio vs. tolerância metrológica                  │
│    • Classificação automática: [ APROVADO ] ou [ REPROVADO ]            │
└────────────────────────────────────┬────────────────────────────────────┘
                                     │
                                     ▼
┌─────────────────────────────────────────────────────────────────────────┐
│ 5. SAÍDAS OPERACIONAIS (Schulz_Calibracao.exe)                          │
│    • Exibição imediata do status na interface gráfica                   │
│    • Exportação do certificado para dist/certificados_emitidos/         │
│      (Ex.: Certificado_00009_2026_703.1208)                             │
└─────────────────────────────────────────────────────────────────────────┘

### 2.3 Schulz_AV04/
├── Projeto_AV01/                  # Documentação de requisitos e regras de saneamento (AV 01)
├── Projeto_AV02/                  # Modelagem ER e scripts do banco SQLite (AV 02)
├── Projeto_AV03/                  # Classes POO e protótipo de validação metrológica (AV 03)
├── dist/                          # Pacote de distribuição gerado pelo build
│   ├── Schulz_Calibracao.exe      # Executável final da aplicação Windows
│   ├── metrologia_schulz.db       # Banco de dados SQLite operacional
│   ├── entrada_mmc_703_1208.csv   # Massa de dados de entrada para processamento
│   └── certificados_emitidos/     # Diretório de saída dos certificados gerados
├── 07_gerador_certificado.py      # Código-fonte integrado (ETL + GUI + Motor de Certificados)
├── 08_mvp_final_manual.md         # Documentação técnica e manual operacional (este documento)
├── Schulz_Calibracao.spec         # Arquivo de especificação do PyInstaller
├── build_exe.bat                  # Script automatizado de compilação do executável
├── metrologia_schulz.db           # Banco de dados SQLite na raiz de desenvolvimento
├── entrada_mmc_703_1208.csv       # Planilha CSV de referência na raiz
└── README.md                      # Visão geral e instruções rápidas do repositório