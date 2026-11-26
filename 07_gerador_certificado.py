import csv
import hashlib
import os
import re
import sqlite3
import sys
import unicodedata
import webbrowser
from datetime import datetime
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

try:
    import openpyxl
    HAS_OPENPYXL = True
except ImportError:
    HAS_OPENPYXL = False


def get_base_dir() -> str:
    """Garante que o banco e certificados fiquem na pasta do .exe ou do script."""
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


BASE_DIR = get_base_dir()
DB_PATH = os.path.join(BASE_DIR, "metrologia_schulz.db")
CERT_DIR = os.path.join(BASE_DIR, "certificados_emitidos")
os.makedirs(CERT_DIR, exist_ok=True)


# ==============================================================================
# CAMADA DE PERSISTÊNCIA (MANTENDO COMPATIBILIDADE COM A AV 03)
# ==============================================================================
class DatabaseManager:
    """Gerencia a conexão com o SQLite e mantém o esquema relacional da AV 03 + auditoria."""

    def __init__(self, db_name: str = DB_PATH):
        self.db_name = db_name

    def get_connection(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_name)
        conn.execute("PRAGMA foreign_keys = ON;")
        return conn

    def inicializar_banco(self):
        conn = self.get_connection()
        try:
            cursor = conn.cursor()

            # Tabelas originais da AV 03
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS tecnicos (
                    matricula TEXT PRIMARY KEY,
                    nome TEXT NOT NULL,
                    setor TEXT NOT NULL
                )
            """)

            cursor.execute("""
                CREATE TABLE IF NOT EXISTS equipamentos (
                    codigo_tag TEXT PRIMARY KEY,
                    descricao TEXT NOT NULL,
                    fabricante TEXT NOT NULL
                )
            """)

            cursor.execute("""
                CREATE TABLE IF NOT EXISTS medicoes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    matricula_tecnico TEXT,
                    codigo_equipamento TEXT,
                    valor_nominal REAL,
                    valor_medido REAL,
                    tolerancia REAL,
                    data_ensaio TEXT,
                    status TEXT,
                    FOREIGN KEY (matricula_tecnico) REFERENCES tecnicos(matricula),
                    FOREIGN KEY (codigo_equipamento) REFERENCES equipamentos(codigo_tag)
                )
            """)

            # Garante colunas estendidas caso o banco venha da AV 03 sem elas
            colunas_medicoes = [
                row[1] for row in cursor.execute("PRAGMA table_info(medicoes)").fetchall()
            ]
            if "caracteristica" not in colunas_medicoes:
                cursor.execute("ALTER TABLE medicoes ADD COLUMN caracteristica TEXT DEFAULT 'GERAL'")
            if "desvio" not in colunas_medicoes:
                cursor.execute("ALTER TABLE medicoes ADD COLUMN desvio REAL DEFAULT 0.0")
            if "arquivo_origem" not in colunas_medicoes:
                cursor.execute("ALTER TABLE medicoes ADD COLUMN arquivo_origem TEXT DEFAULT 'MANUAL'")

            # Tabela de certificados emitidos (Rastreabilidade e Hash SHA-256 - AV 01/AV 02)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS certificados (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    numero_certificado TEXT UNIQUE NOT NULL,
                    codigo_equipamento TEXT NOT NULL,
                    matricula_tecnico TEXT NOT NULL,
                    resultado_global TEXT NOT NULL,
                    total_itens INTEGER NOT NULL,
                    itens_reprovados INTEGER NOT NULL,
                    hash_sha256 TEXT NOT NULL,
                    data_emissao TEXT NOT NULL,
                    FOREIGN KEY (codigo_equipamento) REFERENCES equipamentos(codigo_tag),
                    FOREIGN KEY (matricula_tecnico) REFERENCES tecnicos(matricula)
                )
            """)

            conn.commit()
        finally:
            conn.close()


# ==============================================================================
# CLASSES DE DOMÍNIO (POO - AV 03)
# ==============================================================================
class Tecnico:
    def __init__(self, matricula: str, nome: str, setor: str):
        self.matricula = matricula
        self.nome = nome
        self.setor = setor

    def salvar(self, db_manager: DatabaseManager):
        conn = db_manager.get_connection()
        try:
            cursor = conn.cursor()
            cursor.execute("""
                INSERT INTO tecnicos (matricula, nome, setor)
                VALUES (?, ?, ?)
                ON CONFLICT(matricula) DO UPDATE SET
                    nome = excluded.nome,
                    setor = excluded.setor
            """, (self.matricula, self.nome, self.setor))
            conn.commit()
        finally:
            conn.close()


class Equipamento:
    def __init__(self, codigo_tag: str, descricao: str, fabricante: str):
        self.codigo_tag = codigo_tag
        self.descricao = descricao
        self.fabricante = fabricante

    def salvar(self, db_manager: DatabaseManager):
        conn = db_manager.get_connection()
        try:
            cursor = conn.cursor()
            cursor.execute("""
                INSERT INTO equipamentos (codigo_tag, descricao, fabricante)
                VALUES (?, ?, ?)
                ON CONFLICT(codigo_tag) DO UPDATE SET
                    descricao = excluded.descricao,
                    fabricante = excluded.fabricante
            """, (self.codigo_tag, self.descricao, self.fabricante))
            conn.commit()
        finally:
            conn.close()


class Medicao:
    def __init__(
        self,
        tecnico: Tecnico,
        equipamento: Equipamento,
        valor_nominal: float,
        valor_medido: float,
        tolerancia: float,
        caracteristica: str = "GERAL",
        data_ensaio: str = None,
        arquivo_origem: str = "MANUAL",
    ):
        self.tecnico = tecnico
        self.equipamento = equipamento
        self.valor_nominal = float(valor_nominal)
        self.valor_medido = float(valor_medido)
        # RH-15: Resolver sinal invertido das tolerâncias usando valor absoluto
        self.tolerancia = abs(float(tolerancia))
        self.caracteristica = caracteristica
        self.data_ensaio = data_ensaio or datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        self.arquivo_origem = arquivo_origem
        self.desvio = round(abs(self.valor_medido - self.valor_nominal), 6)
        self.status = self.validar_tolerancia()

    def validar_tolerancia(self) -> str:
        # Regra metrológica AV 01 / AV 03: Erro Absoluto <= Tolerância
        if round(self.desvio, 6) <= round(self.tolerancia, 6):
            return "APROVADO"
        return "REPROVADO"

    def salvar(self, db_manager: DatabaseManager):
        conn = db_manager.get_connection()
        try:
            cursor = conn.cursor()
            cursor.execute("""
                INSERT INTO medicoes (
                    matricula_tecnico, codigo_equipamento, caracteristica,
                    valor_nominal, valor_medido, tolerancia, desvio,
                    data_ensaio, status, arquivo_origem
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                self.tecnico.matricula,
                self.equipamento.codigo_tag,
                self.caracteristica,
                self.valor_nominal,
                self.valor_medido,
                self.tolerancia,
                self.desvio,
                self.data_ensaio,
                self.status,
                self.arquivo_origem,
            ))
            conn.commit()
        finally:
            conn.close()


# ==============================================================================
# MÓDULO DE INGESTÃO E SANEAMENTO (ETL - REGRAS AV 01)
# ==============================================================================
class SaneadorETL:
    """Aplica as regras de higienização (RH) da AV 01 antes de persistir no SQLite."""

    PLACEHOLDERS_NULOS = {"", "na", "n/a", "null", "none", "nao consta", "não consta", "-", "--", "#value!", "#ref!"}

    @staticmethod
    def calcular_hash_arquivo(caminho: str) -> str:
        """RH-02: Preserva rastreabilidade via SHA-256 do arquivo de origem."""
        sha = hashlib.sha256()
        with open(caminho, "rb") as f:
            for bloco in iter(lambda: f.read(65536), b""):
                sha.update(bloco)
        return sha.hexdigest()

    @classmethod
    def normalizar_texto(cls, valor) -> str:
        """RH-08 & RH-09: Remove espaços duplicados, caracteres de controle e trata nulos."""
        if valor is None:
            return ""
        texto = unicodedata.normalize("NFC", str(valor)).strip()
        texto = re.sub(r"[\x00-\x1f\x7f]", "", texto)
        texto = re.sub(r"\s+", " ", texto)
        if texto.lower() in cls.PLACEHOLDERS_NULOS:
            return ""
        return texto

    @classmethod
    def normalizar_chave(cls, valor) -> str:
        """RH-10: Padroniza TAGs e nomes de características (sem acento/espaço extra, caixa alta)."""
        texto = cls.normalizar_texto(valor)
        sem_acento = "".join(
            c for c in unicodedata.normalize("NFD", texto)
            if unicodedata.category(c) != "Mn"
        )
        return re.sub(r"[^A-Z0-9._-]", "_", sem_acento.upper()).strip("_")

    @classmethod
    def converter_decimal(cls, valor) -> float:
        """RH-13: Coerção numérica segura (vírgula decimal -> ponto, remove unidades como ° ou mm)."""
        if isinstance(valor, (int, float)):
            return float(valor)
        texto = cls.normalizar_texto(valor)
        if not texto:
            raise ValueError("Valor numérico ausente ou nulo.")
        texto = texto.replace("mm", "").replace("°", "").replace(",", ".").strip()
        return float(texto)

    @classmethod
    def validar_plano_homologado(cls, texto_identificador: str):
        """RH-22 / RN-06: Bloqueia arquivos ou planos marcados como TESTE."""
        if "TESTE" in texto_identificador.upper():
            raise ValueError(
                f"Bloqueio de Segurança (RN-06): O identificador '{texto_identificador}' "
                "contém marcador de plano não homologado ('TESTE')."
            )

    @classmethod
    def importar_planilha(cls, caminho: str, db_manager: DatabaseManager) -> dict:
        nome_arquivo = os.path.basename(caminho)
        cls.validar_plano_homologado(nome_arquivo)
        hash_origem = cls.calcular_hash_arquivo(caminho)

        ext = os.path.splitext(caminho)[1].lower()
        linhas_brutas = []

        if ext == ".csv":
            with open(caminho, "r", encoding="utf-8-sig", errors="replace") as f:
                amostra = f.read(2048)
                f.seek(0)
                delimitador = ";" if amostra.count(";") >= amostra.count(",") else ","
                leitor = csv.DictReader(f, delimiter=delimitador)
                for row in leitor:
                    linhas_brutas.append(row)
        elif ext in (".xlsx", ".xlsm"):
            if not HAS_OPENPYXL:
                raise RuntimeError("Biblioteca 'openpyxl' não instalada. Use CSV ou instale openpyxl.")
            wb = openpyxl.load_workbook(caminho, data_only=True)
            ws = wb.active
            rows = list(ws.iter_rows(values_only=True))
            if not rows:
                raise ValueError("A planilha Excel está vazia.")
            cabecalho = [cls.normalizar_texto(c).lower() for c in rows[0]]
            for r in rows[1:]:
                if any(cell is not None for cell in r):
                    linhas_brutas.append(dict(zip(cabecalho, r)))
        else:
            raise ValueError("Formato não suportado. Selecione um arquivo .CSV ou .XLSX.")

        if not linhas_brutas:
            raise ValueError("Nenhum registro válido encontrado na planilha.")

        importados = 0
        aprovados = 0
        reprovados = 0
        rejeitados_log = []

        for idx, raw in enumerate(linhas_brutas, start=2):
            row = {cls.normalizar_texto(k).lower(): v for k, v in raw.items() if k is not None}

            try:
                matricula = cls.normalizar_chave(row.get("matricula_tecnico") or row.get("matricula") or "T001")
                nome_tec = cls.normalizar_texto(row.get("nome_tecnico") or row.get("tecnico") or "Carlos Silva")
                setor = cls.normalizar_texto(row.get("setor") or "Metrologia Industrial")

                tag = cls.normalizar_chave(row.get("codigo_equipamento") or row.get("tag") or row.get("equipamento"))
                if not tag:
                    raise ValueError("TAG do equipamento ausente.")
                cls.validar_plano_homologado(tag)

                descricao = cls.normalizar_texto(row.get("descricao") or f"Dispositivo {tag}")
                fabricante = cls.normalizar_texto(row.get("fabricante") or "Schulz / Carl Zeiss")
                caracteristica = cls.normalizar_chave(row.get("caracteristica") or f"ITEM_{idx - 1}")

                nominal = cls.converter_decimal(row.get("valor_nominal") or row.get("nominal"))
                medido = cls.converter_decimal(row.get("valor_medido") or row.get("actual") or row.get("medido"))
                tol = cls.converter_decimal(row.get("tolerancia") or row.get("tol"))

                tec = Tecnico(matricula, nome_tec, setor)
                tec.salvar(db_manager)

                eq = Equipamento(tag, descricao, fabricante)
                eq.salvar(db_manager)

                med = Medicao(
                    tecnico=tec,
                    equipamento=eq,
                    valor_nominal=nominal,
                    valor_medido=medido,
                    tolerancia=tol,
                    caracteristica=caracteristica,
                    arquivo_origem=f"{nome_arquivo} (SHA256:{hash_origem[:10]})",
                )
                med.salvar(db_manager)

                importados += 1
                if med.status == "APROVADO":
                    aprovados += 1
                else:
                    reprovados += 1

            except Exception as err:
                rejeitados_log.append(f"Linha {idx}: {err}")

        return {
            "arquivo": nome_arquivo,
            "hash": hash_origem,
            "importados": importados,
            "aprovados": aprovados,
            "reprovados": reprovados,
            "rejeitados": rejeitados_log,
        }


# ==============================================================================
# MOTOR DE EMISSÃO DE CERTIFICADOS (CONSULTA JOIN + PARECER GLOBAL)
# ==============================================================================
class GeradorCertificado:
    """Consulta relacional (JOIN) no SQLite e gera certificado auditável com hash SHA-256."""

    def __init__(self, db_manager: DatabaseManager):
        self.db_manager = db_manager

    def emitir_por_equipamento(self, codigo_tag: str) -> dict:
        conn = self.db_manager.get_connection()
        try:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT
                    m.id,
                    t.matricula,
                    t.nome,
                    t.setor,
                    e.codigo_tag,
                    e.descricao,
                    e.fabricante,
                    m.caracteristica,
                    m.valor_nominal,
                    m.valor_medido,
                    m.tolerancia,
                    m.desvio,
                    m.data_ensaio,
                    m.status
                FROM medicoes m
                JOIN tecnicos t ON m.matricula_tecnico = t.matricula
                JOIN equipamentos e ON m.codigo_equipamento = e.codigo_tag
                WHERE e.codigo_tag = ?
                ORDER BY m.id ASC
            """, (codigo_tag,))
            registros = cursor.fetchall()

            if not registros:
                raise ValueError(f"Nenhuma medição encontrada para a TAG '{codigo_tag}'.")

            total_itens = len(registros)
            reprovados = sum(1 for r in registros if r[13] == "REPROVADO")
            # RN-02: Aprovado somente se TODAS as características estiverem conformes
            resultado_global = "APROVADO" if reprovados == 0 else "REPROVADO"

            agora = datetime.now()
            seq = cursor.execute("SELECT COUNT(*) + 1 FROM certificados").fetchone()[0]
            numero_cert = f"{seq:05d}/{agora.year}"
            data_emissao = agora.strftime("%Y-%m-%d %H:%M:%S")

            _, mat_tec, nome_tec, setor_tec, tag, desc_eq, fab_eq, *_ = registros[-1]

            payload_hash = f"{numero_cert}|{tag}|{mat_tec}|{resultado_global}|{total_itens}|{reprovados}|{data_emissao}"
            hash_cert = hashlib.sha256(payload_hash.encode("utf-8")).hexdigest()

            cursor.execute("""
                INSERT INTO certificados (
                    numero_certificado, codigo_equipamento, matricula_tecnico,
                    resultado_global, total_itens, itens_reprovados,
                    hash_sha256, data_emissao
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                numero_cert, tag, mat_tec, resultado_global,
                total_itens, reprovados, hash_cert, data_emissao
            ))
            conn.commit()

            arquivo_html = self._renderizar_certificado_html(
                numero_cert=numero_cert,
                data_emissao=data_emissao,
                tag=tag,
                descricao=desc_eq,
                fabricante=fab_eq,
                tecnico_nome=nome_tec,
                tecnico_mat=mat_tec,
                tecnico_setor=setor_tec,
                resultado_global=resultado_global,
                registros=registros,
                hash_cert=hash_cert,
            )

            return {
                "numero": numero_cert,
                "tag": tag,
                "resultado_global": resultado_global,
                "total_itens": total_itens,
                "reprovados": reprovados,
                "hash": hash_cert,
                "arquivo_html": arquivo_html,
            }
        finally:
            conn.close()

    def _renderizar_certificado_html(self, **dados) -> str:
        cor_status = "#1b7a3d" if dados["resultado_global"] == "APROVADO" else "#b91c1c"
        fundo_status = "#dcfce7" if dados["resultado_global"] == "APROVADO" else "#fee2e2"

        linhas_html = ""
        for r in dados["registros"]:
            st = r[13]
            cor_linha = "#1b7a3d" if st == "APROVADO" else "#b91c1c"
            linhas_html += f"""
            <tr>
                <td>{r[0]}</td>
                <td>{r[7]}</td>
                <td>{r[8]:.4f}</td>
                <td>{r[9]:.4f}</td>
                <td>±{r[10]:.4f}</td>
                <td>{r[11]:.4f}</td>
                <td>{r[12]}</td>
                <td style="color:{cor_linha}; font-weight:bold;">{st}</td>
            </tr>
            """

        html = f"""<!DOCTYPE html>
<html lang="pt-BR">
<head>
<meta charset="UTF-8">
<title>Certificado de Calibração {dados['numero_cert']}</title>
<style>
    body {{ font-family: Arial, sans-serif; margin: 32px; color: #1f2937; }}
    .header {{ border-bottom: 3px solid #004b87; padding-bottom: 12px; display: flex; justify-content: space-between; }}
    .title {{ color: #004b87; font-size: 20px; font-weight: bold; }}
    .badge {{ background: {fundo_status}; color: {cor_status}; border: 2px solid {cor_status};
              padding: 10px 18px; font-size: 18px; font-weight: bold; border-radius: 6px; }}
    .box {{ background: #f8fafc; border: 1px solid #cbd5e1; padding: 14px; margin-top: 16px; border-radius: 4px; }}
    table {{ width: 100%; border-collapse: collapse; margin-top: 18px; font-size: 13px; }}
    th {{ background: #004b87; color: #fff; padding: 8px; text-align: left; }}
    td {{ border: 1px solid #cbd5e1; padding: 7px; }}
    .footer {{ margin-top: 24px; font-size: 11px; color: #475569; border-top: 1px solid #cbd5e1; padding-top: 10px; }}
</style>
</head>
<body>
    <div class="header">
        <div>
            <div class="title">SCHULZ S.A. — LABORATÓRIO DE METROLOGIA</div>
            <div>Certificado Oficial de Calibração Nº <strong>{dados['numero_cert']}</strong></div>
            <div>Data de Emissão: {dados['data_emissao']}</div>
        </div>
        <div class="badge">PARECER GLOBAL: {dados['resultado_global']}</div>
    </div>

    <div class="box">
        <strong>Equipamento / Dispositivo (TAG):</strong> {dados['tag']} — {dados['descricao']} ({dados['fabricante']})<br>
        <strong>Técnico Executante:</strong> {dados['tecnico_nome']} (Matrícula: {dados['tecnico_mat']} | Setor: {dados['tecnico_setor']})<br>
        <strong>Critério de Aceitação:</strong> Erro Absoluto (|Medido - Nominal|) &le; Tolerância em 100% das características.
    </div>

    <table>
        <thead>
            <tr>
                <th>ID</th>
                <th>Característica</th>
                <th>Nominal (mm)</th>
                <th>Medido (mm)</th>
                <th>Tolerância (mm)</th>
                <th>Desvio Abs. (mm)</th>
                <th>Data Ensaio</th>
                <th>Conformidade</th>
            </tr>
        </thead>
        <tbody>
            {linhas_html}
        </tbody>
    </table>

    <div class="footer">
        <strong>Assinatura Digital / Integridade (SHA-256):</strong> {dados.get('hash_cert') or dados.get('hash') or 'N/D'}<br>
        Documento gerado automaticamente pelo MVP Sistema de Metrologia Schulz S.A. (Bloqueio contra edição manual ativo).
    </div>
</body>
</html>
"""
        nome_limpo = str(dados.get("numero_cert") or dados.get("numero") or "CERT").replace("/", "_")
        caminho_saida = os.path.join(CERT_DIR, f"Certificado_{nome_limpo}_{dados['tag']}.html")
        with open(caminho_saida, "w", encoding="utf-8") as f:
            f.write(html)
        return caminho_saida


# ==============================================================================
# INTERFACE GRÁFICA OPERACIONAL (TKINTER - SEM DEPENDÊNCIA DE TERMINAL/IDE)
# ==============================================================================
class AppMetrologiaSchulz(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Schulz S.A. — Sistema Integrado de Metrologia e Certificados (MVP AV04)")
        self.geometry("980x640")
        self.configure(bg="#f1f5f9")

        self.db = DatabaseManager()
        self.db.inicializar_banco()
        self.gerador = GeradorCertificado(self.db)

        self._construir_interface()
        self.atualizar_tabela()

    def _construir_interface(self):
        # Cabeçalho Institucional
        topo = tk.Frame(self, bg="#004b87", height=64)
        topo.pack(fill=tk.X)
        tk.Label(
            topo,
            text="SCHULZ S.A. | Automação de Calibração e Emissão de Certificados",
            bg="#004b87",
            fg="white",
            font=("Segoe UI", 14, "bold"),
            padx=16,
            pady=14,
        ).pack(side=tk.LEFT)

        # Barra de Ações Principais
        barra = tk.Frame(self, bg="#e2e8f0", pady=10, padx=12)
        barra.pack(fill=tk.X)

        tk.Button(
            barra,
            text="1. Importar Planilha (CSV / XLSX)",
            command=self.acao_importar_planilha,
            bg="#0284c7",
            fg="white",
            font=("Segoe UI", 10, "bold"),
            padx=12,
            pady=6,
            relief=tk.FLAT,
        ).pack(side=tk.LEFT, padx=4)

        tk.Button(
            barra,
            text="Gerar Planilha Exemplo (Caso 703.1208)",
            command=self.acao_gerar_exemplo,
            bg="#475569",
            fg="white",
            font=("Segoe UI", 9),
            padx=10,
            pady=6,
            relief=tk.FLAT,
        ).pack(side=tk.LEFT, padx=4)

        tk.Label(barra, text="TAG para Certificado:", bg="#e2e8f0", font=("Segoe UI", 10, "bold")).pack(
            side=tk.LEFT, padx=(20, 4)
        )
        self.combo_tag = ttk.Combobox(barra, width=18, state="readonly", font=("Segoe UI", 10))
        self.combo_tag.pack(side=tk.LEFT, padx=4)

        tk.Button(
            barra,
            text="2. Emitir Certificado Oficial",
            command=self.acao_emitir_certificado,
            bg="#15803d",
            fg="white",
            font=("Segoe UI", 10, "bold"),
            padx=12,
            pady=6,
            relief=tk.FLAT,
        ).pack(side=tk.LEFT, padx=6)

        # Painel de Resumo / Métricas
        self.lbl_resumo = tk.Label(
            self,
            text="Carregando registros do SQLite...",
            bg="#f1f5f9",
            fg="#0f172a",
            font=("Segoe UI", 10, "bold"),
            anchor="w",
            padx=16,
            pady=8,
        )
        self.lbl_resumo.pack(fill=tk.X)

        # Tabela Relacional (JOIN)
        frame_tabela = tk.Frame(self, padx=14, pady=4, bg="#f1f5f9")
        frame_tabela.pack(fill=tk.BOTH, expand=True)

        colunas = ("id", "tag", "tecnico", "caracteristica", "nominal", "medido", "tolerancia", "desvio", "status")
        self.tree = ttk.Treeview(frame_tabela, columns=colunas, show="headings", height=16)

        cabecalhos = {
            "id": ("ID", 45),
            "tag": ("TAG Equip.", 100),
            "tecnico": ("Técnico", 130),
            "caracteristica": ("Característica", 150),
            "nominal": ("Nominal", 85),
            "medido": ("Medido", 85),
            "tolerancia": ("Tol. (±)", 85),
            "desvio": ("Desvio Abs.", 85),
            "status": ("Status", 105),
        }
        for col, (titulo, largura) in cabecalhos.items():
            self.tree.heading(col, text=titulo)
            self.tree.column(col, width=largura, anchor=tk.CENTER)

        self.tree.tag_configure("APROVADO", foreground="#15803d")
        self.tree.tag_configure("REPROVADO", foreground="#b91c1c")

        scroll = ttk.Scrollbar(frame_tabela, orient=tk.VERTICAL, command=self.tree.yview)
        self.tree.configure(yscroll=scroll.set)
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scroll.pack(side=tk.RIGHT, fill=tk.Y)

        # Rodapé de Status
        self.lbl_status = tk.Label(
            self,
            text=f"Banco SQLite conectado: {DB_PATH}",
            bg="#cbd5e1",
            fg="#1e293b",
            font=("Segoe UI", 9),
            anchor="w",
            padx=12,
            pady=4,
        )
        self.lbl_status.pack(fill=tk.X)

    def atualizar_tabela(self):
        for item in self.tree.get_children():
            self.tree.delete(item)

        conn = self.db.get_connection()
        try:
            cursor = conn.cursor()
            rows = cursor.execute("""
                SELECT m.id, e.codigo_tag, t.nome, m.caracteristica,
                       m.valor_nominal, m.valor_medido, m.tolerancia, m.desvio, m.status
                FROM medicoes m
                JOIN tecnicos t ON m.matricula_tecnico = t.matricula
                JOIN equipamentos e ON m.codigo_equipamento = e.codigo_tag
                ORDER BY m.id DESC
            """).fetchall()

            tags_disponiveis = sorted({r[1] for r in rows})
            self.combo_tag["values"] = tags_disponiveis
            if tags_disponiveis and not self.combo_tag.get():
                self.combo_tag.set(tags_disponiveis[0])

            total = len(rows)
            aprov = sum(1 for r in rows if r[8] == "APROVADO")
            reprov = total - aprov
            self.lbl_resumo.config(
                text=f"Registros Consolidados no SQLite: {total} ensaios  |  APROVADOS: {aprov}  |  REPROVADOS: {reprov}"
            )

            for r in rows:
                desvio_calc = r[7] if r[7] is not None else abs(r[5] - r[4])
                valores = (
                    r[0],
                    r[1],
                    r[2],
                    r[3] or "GERAL",
                    f"{r[4]:.4f}",
                    f"{r[5]:.4f}",
                    f"{r[6]:.4f}",
                    f"{desvio_calc:.4f}",
                    r[8],
                )
                self.tree.insert("", tk.END, values=valores, tags=(r[8],))
        finally:
            conn.close()

    def acao_importar_planilha(self):
        caminho = filedialog.askopenfilename(
            title="Selecione a Planilha de Medição da MMC",
            filetypes=[("Planilhas suportadas", "*.csv *.xlsx *.xlsm"), ("Todos os arquivos", "*.*")],
        )
        if not caminho:
            return

        try:
            res = SaneadorETL.importar_planilha(caminho, self.db)
            self.atualizar_tabela()
            msg = (
                f"Arquivo: {res['arquivo']}\n"
                f"SHA-256: {str(res.get('hash') or '')[:16]}...\n\n"
                f"Ensaios gravados no SQLite: {res['importados']}\n"
                f"• Aprovados: {res['aprovados']}\n"
                f"• Reprovados: {res['reprovados']}"
            )
            if res["rejeitados"]:
                msg += f"\n\nLinhas em quarentena ({len(res['rejeitados'])}):\n" + "\n".join(res["rejeitados"][:5])
            messagebox.showinfo("Ingestão ETL Concluída", msg)
            self.lbl_status.config(text=f"Última importação: {res['arquivo']} ({res['importados']} registros).")
        except Exception as e:
            messagebox.showerror("Erro de Saneamento / Validação", str(e))

    def acao_emitir_certificado(self):
        tag =            self.combo_tag.get().strip()
        if not tag:            
            messagebox.showwarning("Aviso", "Selecione a TAG do equipamento para emitir o certificado.")
            return
        try:
          cert = self.gerador.emitir_por_equipamento(tag)
          if not isinstance(cert, dict):
            cert = {}
          num_cert = (
              cert.get("numero")
              or cert.get("numero_certificado")
              or cert.get("codigo_certificado")
              or cert.get("id")
              or tag
          )
          tag_cert = cert.get("tag") or cert.get("codigo_equipamento") or tag
          parecer = (
              cert.get("resultado_global") or cert.get("parecer") or "N/D"
          )
          total_itens = cert.get("total_itens", 0)
          reprovados = cert.get("reprovados", 0)
          hash_cert = str(cert.get("hash") or cert.get("hash_sha256") or "N/D")
          msg = (
              f"Certificado Nº {num_cert} emitido com sucesso!\n\n"
              f"Equipamento (TAG): {tag_cert}\n"
              f"PARECER GLOBAL: {parecer}\n"
              f"Total de Características: {total_itens} (Reprovadas:"
              f" {reprovados})\n"
              f"Hash SHA-256: {hash_cert[:24]}...\n\n"
              "Deseja abrir o certificado no navegador para impressão/PDF?"
          )
          arquivo_html = cert.get("arquivo_html") or cert.get("caminho_html")
          if messagebox.askyesno("Certificado Emitido", msg):
            if arquivo_html:
              webbrowser.open(f"file://{os.path.abspath(arquivo_html)}")
            else:
              messagebox.showwarning(
                  "Aviso",
                  "Certificado emitido, mas o caminho do arquivo HTML não foi"
                  " retornado.",
              )
          self.lbl_status.config(
              text=f"Certificado {num_cert} gerado ({parecer})."
          )
        except Exception as e:
          messagebox.showerror(
              "Erro ao Emitir Certificado", f"{type(e).__name__}: {repr(e)}"
          )
    def acao_gerar_exemplo(self):
        caminho_csv = os.path.join(BASE_DIR, "entrada_mmc_703_1208.csv")
        dados_exemplo = [
            ["matricula_tecnico", "nome_tecnico", "setor", "codigo_equipamento", "descricao", "fabricante", "caracteristica", "valor_nominal", "valor_medido", "tolerancia"],
            ["T001", "Carlos Silva", "Metrologia Industrial", "703.1208", "Dispositivo de Controle Dimensional", "Carl Zeiss", "13P_POSICAO_1", "10,0000", "10,9590", "0,1000"],
            ["T001", "Carlos Silva", "Metrologia Industrial", "703.1208", "Dispositivo de Controle Dimensional", "Carl Zeiss", "106P_POSICAO_2", "25,0000", "25,8678", "0,1000"],
            ["T001", "Carlos Silva", "Metrologia Industrial", "703.1208", "Dispositivo de Controle Dimensional", "Carl Zeiss", "14P_DIAMETRO_1", "15,0000", "15,0320", "0,1000"],
            ["T002", "Mariana Souza", "Metrologia Industrial", "MIC-05", "Micrômetro Externo 0-25mm", "Mitutoyo", "PONTO_01", "5,0000", "5,0020", "0,0100"],
            ["T002", "Mariana Souza", "Metrologia Industrial", "MIC-05", "Micrômetro Externo 0-25mm", "Mitutoyo", "PONTO_02", "20,0000", "20,0040", "0,0100"],
        ]
        with open(caminho_csv, "w", newline="", encoding="utf-8-sig") as f:
            writer = csv.writer(f, delimiter=";")
            writer.writerows(dados_exemplo)
        messagebox.showinfo(
            "Planilha de Teste Criada",
            f"Arquivo gerado em:\n{caminho_csv}\n\nAgora clique em '1. Importar Planilha (CSV / XLSX)' e selecione esse arquivo.",
        )


if __name__ == "__main__":
    app = AppMetrologiaSchulz()
    app.mainloop()