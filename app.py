import functools
import os
import re
import shutil
import sqlite3
import unicodedata
from datetime import date, datetime, timedelta
from pathlib import Path

from dotenv import load_dotenv
from flask import Flask, flash, g, jsonify, redirect, render_template, request, send_file, send_from_directory, session, url_for
from flask_wtf.csrf import CSRFProtect
from werkzeug.security import check_password_hash, generate_password_hash

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "controle_remessa.db"
SCHEMA_PATH = BASE_DIR / "schema.sql"
BACKUP_DIR = BASE_DIR / "backups"
FOTOS_DIR = BASE_DIR / "static" / "fotos_estampas"
FOTOS_DIR.mkdir(parents=True, exist_ok=True)
FOTOS_PLANO_DIR = BASE_DIR / "static" / "fotos_plano_corte"
FOTOS_PLANO_DIR.mkdir(parents=True, exist_ok=True)

EXTENSOES_FOTO = {".jpg", ".jpeg", ".png", ".webp"}

PERMISSOES_DISPONIVEIS = [
    ("ver_fechamento", "Ver menu Fechamento Mensal"),
    ("ver_exportar_importar", "Ver menu Exportar/Importar em Massa"),
    ("ver_historico", "Ver menu Histórico"),
    ("ver_ajuda", "Ver menu Ajuda"),
    ("ver_aprender_sql", "Ver menu Aprender SQL"),
    ("alterar_excluir_remessa", "Editar/Excluir Remessas e itens"),
    ("alterar_excluir_retorno", "Editar/Excluir Retornos"),
    ("alterar_excluir_fechamento", "Pagar/Desfazer Fechamento"),
    ("gerenciar_usuarios", "Gerenciar Usuários do Sistema (ver, criar, senhas e permissões)"),
    ("vendedor", "Acesso ao Módulo de Pedidos de Venda"),
]


def _migrar_banco():
    con = sqlite3.connect(DB_PATH)
    migrações = [
        "ALTER TABLE cores_estampas ADD COLUMN foto TEXT",
        """CREATE TABLE IF NOT EXISTS materias_primas (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            codigo TEXT NOT NULL UNIQUE,
            descricao TEXT NOT NULL
        )""",
        """CREATE TABLE IF NOT EXISTS produto_composicao (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            produto_id INTEGER NOT NULL REFERENCES produtos(id),
            materia_prima_id INTEGER NOT NULL REFERENCES materias_primas(id),
            quantidade REAL NOT NULL,
            UNIQUE(produto_id, materia_prima_id)
        )""",
        """CREATE TABLE IF NOT EXISTS planos_corte (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            produto_id INTEGER NOT NULL UNIQUE REFERENCES produtos(id),
            tipo_tecido TEXT,
            fornecedores TEXT,
            largura_tecido REAL,
            comprimento_enfesto REAL,
            num_camadas INTEGER,
            pecas_por_enfesto INTEGER,
            aproveitamento REAL,
            observacoes TEXT,
            foto_produto TEXT,
            foto_encaixe TEXT
        )""",
        "ALTER TABLE planos_corte ADD COLUMN foto_produto TEXT",
        "ALTER TABLE planos_corte ADD COLUMN foto_encaixe TEXT",
        "ALTER TABLE planos_corte ADD COLUMN largura_corte_cm REAL",
        "ALTER TABLE planos_corte ADD COLUMN comprimento_corte_cm REAL",
        "ALTER TABLE planos_corte ADD COLUMN tecido_dobrado INTEGER DEFAULT 0",
        "ALTER TABLE planos_corte ADD COLUMN marca TEXT",
        "ALTER TABLE planos_corte ADD COLUMN colecao TEXT",
        "ALTER TABLE planos_corte ADD COLUMN tamanho_final TEXT",
        "ALTER TABLE planos_corte ADD COLUMN fornecedor1 TEXT",
        "ALTER TABLE planos_corte ADD COLUMN fornecedor2 TEXT",
        "ALTER TABLE planos_corte ADD COLUMN fornecedor3 TEXT",
        "ALTER TABLE planos_corte ADD COLUMN tipo_ziper TEXT",
        "ALTER TABLE planos_corte ADD COLUMN puxadas_min INTEGER",
        "ALTER TABLE planos_corte ADD COLUMN puxadas_max INTEGER",
        "ALTER TABLE planos_corte ADD COLUMN formato_produto TEXT DEFAULT 'retangular'",
        "ALTER TABLE planos_corte ADD COLUMN diametro_cm REAL",
        "ALTER TABLE planos_corte ADD COLUMN qtd_redondas_por_retangular INTEGER DEFAULT 1",
        "ALTER TABLE materias_primas ADD COLUMN unidade TEXT NOT NULL DEFAULT 'UN'",
        "ALTER TABLE planos_corte ADD COLUMN tem_frente_fundo INTEGER NOT NULL DEFAULT 0",
        "ALTER TABLE planos_corte ADD COLUMN largura_frente_cm REAL",
        "ALTER TABLE planos_corte ADD COLUMN comprimento_frente_cm REAL",
        "ALTER TABLE planos_corte ADD COLUMN largura_fundo_cm REAL",
        "ALTER TABLE planos_corte ADD COLUMN comprimento_fundo_cm REAL",
        "ALTER TABLE planos_corte ADD COLUMN largura_fundo_menor_cm REAL",
        "ALTER TABLE planos_corte ADD COLUMN comprimento_fundo_menor_cm REAL",
        "ALTER TABLE remessas ADD COLUMN usuario_nome TEXT",
        "ALTER TABLE retornos ADD COLUMN usuario_nome TEXT",
        """CREATE TABLE IF NOT EXISTS permissoes_usuario (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            usuario_id INTEGER NOT NULL REFERENCES usuarios(id),
            permissao TEXT NOT NULL,
            UNIQUE(usuario_id, permissao)
        )""",
        """CREATE TABLE IF NOT EXISTS fornecedores (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            codigo TEXT NOT NULL UNIQUE,
            nome_razao_social TEXT NOT NULL,
            telefone_empresa TEXT,
            nome_representante TEXT,
            telefone_representante TEXT
        )""",
        "ALTER TABLE planos_corte ADD COLUMN fornecedor1_id INTEGER REFERENCES fornecedores(id)",
        "ALTER TABLE planos_corte ADD COLUMN fornecedor2_id INTEGER REFERENCES fornecedores(id)",
        "ALTER TABLE planos_corte ADD COLUMN fornecedor3_id INTEGER REFERENCES fornecedores(id)",
        "ALTER TABLE planos_corte ADD COLUMN fornecedor4_id INTEGER REFERENCES fornecedores(id)",
        "ALTER TABLE planos_corte ADD COLUMN fornecedor5_id INTEGER REFERENCES fornecedores(id)",
        "ALTER TABLE itens_remessa ADD COLUMN previsao_entrega DATE",
        # ── Módulo Pedidos de Venda ────────────────────────────────────────────
        """CREATE TABLE IF NOT EXISTS clientes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            codigo TEXT NOT NULL UNIQUE,
            nome TEXT NOT NULL,
            cpf_cnpj TEXT,
            telefone TEXT,
            email TEXT,
            endereco TEXT,
            cidade TEXT,
            estado TEXT,
            ativo INTEGER NOT NULL DEFAULT 1,
            criado_em TEXT NOT NULL DEFAULT (date('now','localtime'))
        )""",
        """CREATE TABLE IF NOT EXISTS representantes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nome TEXT NOT NULL,
            codigo TEXT,
            telefone TEXT,
            ativo INTEGER NOT NULL DEFAULT 1
        )""",
        """CREATE TABLE IF NOT EXISTS tabelas_precos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nome TEXT NOT NULL,
            validade_ate TEXT,
            ativa INTEGER NOT NULL DEFAULT 1,
            criado_em TEXT NOT NULL DEFAULT (date('now','localtime'))
        )""",
        """CREATE TABLE IF NOT EXISTS itens_tabela_precos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            tabela_id INTEGER NOT NULL REFERENCES tabelas_precos(id) ON DELETE CASCADE,
            produto_id INTEGER NOT NULL REFERENCES produtos(id),
            preco_unitario REAL NOT NULL,
            UNIQUE(tabela_id, produto_id)
        )""",
        """CREATE TABLE IF NOT EXISTS pedidos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            numero INTEGER NOT NULL UNIQUE,
            data TEXT NOT NULL,
            cliente_id INTEGER NOT NULL REFERENCES clientes(id),
            usuario_id INTEGER NOT NULL REFERENCES usuarios(id),
            representante_id INTEGER REFERENCES representantes(id),
            tabela_id INTEGER REFERENCES tabelas_precos(id),
            status TEXT NOT NULL DEFAULT 'aberto',
            total REAL NOT NULL DEFAULT 0,
            observacao TEXT,
            criado_em TEXT NOT NULL DEFAULT (datetime('now','localtime'))
        )""",
        """CREATE TABLE IF NOT EXISTS itens_pedido (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            pedido_id INTEGER NOT NULL REFERENCES pedidos(id) ON DELETE CASCADE,
            produto_id INTEGER NOT NULL REFERENCES produtos(id),
            cor_estampa_id INTEGER REFERENCES cores_estampas(id),
            cor_estampa_nome TEXT,
            quantidade INTEGER NOT NULL DEFAULT 1,
            preco_unitario REAL NOT NULL DEFAULT 0,
            subtotal REAL NOT NULL DEFAULT 0,
            foto_base64 TEXT,
            obs TEXT
        )""",
        "ALTER TABLE clientes ADD COLUMN ultima_compra TEXT",
        "ALTER TABLE pedidos ADD COLUMN desconto REAL NOT NULL DEFAULT 0",
        "ALTER TABLE pedidos ADD COLUMN cond_pagamento TEXT NOT NULL DEFAULT 'avista'",
        "ALTER TABLE pedidos ADD COLUMN parcelas INTEGER NOT NULL DEFAULT 1",
        """CREATE TABLE IF NOT EXISTS etiquetas_produtos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            codigo TEXT UNIQUE NOT NULL,
            descricao TEXT NOT NULL,
            preco_atacado REAL,
            preco_varejo REAL,
            atualizado_em TEXT DEFAULT (date('now'))
        )""",
        "ALTER TABLE etiquetas_produtos ADD COLUMN preco_promocao REAL",
        "ALTER TABLE etiquetas_produtos ADD COLUMN nome_generico TEXT",
        "ALTER TABLE etiquetas_produtos ADD COLUMN promo_validade TEXT",
        """CREATE TABLE IF NOT EXISTS etiquetas_codigos_bloqueados (
            codigo TEXT PRIMARY KEY,
            bloqueado_em TEXT DEFAULT (date('now'))
        )""",
        """CREATE TABLE IF NOT EXISTS fechamento_ajustes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            terceirizado_id TEXT NOT NULL,
            data_inicio TEXT NOT NULL,
            data_fim TEXT NOT NULL,
            credito REAL NOT NULL DEFAULT 0,
            debito REAL NOT NULL DEFAULT 0,
            observacoes TEXT NOT NULL DEFAULT '',
            UNIQUE(terceirizado_id, data_inicio, data_fim)
        )""",
        """CREATE TABLE IF NOT EXISTS inventario_estoque (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            produto_id INTEGER NOT NULL REFERENCES produtos(id) ON DELETE CASCADE,
            cor TEXT NOT NULL,
            est_atual INTEGER,
            est_min INTEGER,
            est_max INTEGER,
            costureira_1 TEXT,
            costureira_2 TEXT,
            cortado INTEGER,
            est_tecido_pcs INTEGER,
            ref_fornecedor TEXT,
            fornecedor TEXT,
            UNIQUE(produto_id, cor)
        )""",
        "ALTER TABLE inventario_estoque ADD COLUMN est_atual INTEGER",
        "ALTER TABLE inventario_estoque ADD COLUMN foto_estampa TEXT",
        "ALTER TABLE inventario_estoque ADD COLUMN vies TEXT",
        "ALTER TABLE inventario_estoque ADD COLUMN data_alteracao TEXT",
        """CREATE TRIGGER IF NOT EXISTS trg_inv_data_alt
           AFTER UPDATE OF cor, vies, est_atual, est_min, est_max,
                           costureira_1, costureira_2, cortado,
                           est_tecido_pcs, ref_fornecedor, fornecedor
           ON inventario_estoque
           FOR EACH ROW
           WHEN (OLD.cor IS NOT NEW.cor OR OLD.vies IS NOT NEW.vies OR
                 OLD.est_atual IS NOT NEW.est_atual OR
                 OLD.est_min IS NOT NEW.est_min OR
                 OLD.est_max IS NOT NEW.est_max OR
                 OLD.costureira_1 IS NOT NEW.costureira_1 OR
                 OLD.costureira_2 IS NOT NEW.costureira_2 OR
                 OLD.cortado IS NOT NEW.cortado OR
                 OLD.est_tecido_pcs IS NOT NEW.est_tecido_pcs OR
                 OLD.ref_fornecedor IS NOT NEW.ref_fornecedor OR
                 OLD.fornecedor IS NOT NEW.fornecedor)
           BEGIN
               UPDATE inventario_estoque SET data_alteracao = date('now') WHERE id = NEW.id;
           END""",
    ]
    for sql in migrações:
        try:
            con.execute(sql)
            con.commit()
        except sqlite3.OperationalError:
            pass

    # ── Migrar constraint UNIQUE(produto_id, cor) → UNIQUE(produto_id, cor, vies)
    # Necessário para permitir mesma cor com viés diferentes (ex: Candy Color)
    try:
        schema_row = con.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='inventario_estoque'"
        ).fetchone()
        if schema_row:
            schema_sql = schema_row[0] or ''
            if 'UNIQUE(produto_id, cor)' in schema_sql and 'UNIQUE(produto_id, cor, vies)' not in schema_sql:
                con.execute("""CREATE TABLE IF NOT EXISTS inventario_estoque_v2 (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    produto_id INTEGER NOT NULL REFERENCES produtos(id) ON DELETE CASCADE,
                    cor TEXT NOT NULL,
                    vies TEXT,
                    est_atual INTEGER,
                    est_min INTEGER,
                    est_max INTEGER,
                    costureira_1 TEXT,
                    costureira_2 TEXT,
                    cortado TEXT,
                    est_tecido_pcs TEXT,
                    ref_fornecedor TEXT,
                    fornecedor TEXT,
                    foto_estampa TEXT,
                    UNIQUE(produto_id, cor, vies)
                )""")
                con.execute("""INSERT OR IGNORE INTO inventario_estoque_v2
                    SELECT id, produto_id, cor, vies, est_atual, est_min, est_max,
                           costureira_1, costureira_2, cortado, est_tecido_pcs,
                           ref_fornecedor, fornecedor, foto_estampa
                    FROM inventario_estoque""")
                con.execute("DROP TABLE inventario_estoque")
                con.execute("ALTER TABLE inventario_estoque_v2 RENAME TO inventario_estoque")
                con.commit()
    except Exception:
        pass

    # ── Dados iniciais do inventário — produto 13027 (CP BAGUETE MODERN LINHO LISA) ──
    try:
        p13027 = con.execute("SELECT id FROM produtos WHERE codigo='13027'").fetchone()
        if p13027:
            cores_13027 = [
                ("Caramelo", "214", None),
                ("Palha",    "204", None),
                ("Canela",   "828", None),
                ("Azul",     "730", None),
                ("Tabaco",   "840", None),
                ("Cinza Escuro", "903", None),
                ("Cru",      "200", None),
                ("Cinza Claro", "Gelo", "Edan"),
                ("Marinho",  None,  None),
                ("Palha Esc", None, None),
            ]
            for cor, ref, forn in cores_13027:
                con.execute(
                    "INSERT OR IGNORE INTO inventario_estoque (produto_id, cor, ref_fornecedor, fornecedor) VALUES (?,?,?,?)",
                    (p13027["id"], cor, ref, forn)
                )
            con.commit()
    except Exception:
        pass

    # ── Dados iniciais do inventário — produto 13040 (CP ALMOF DONATELLA) ──────
    try:
        p13040 = con.execute("SELECT id FROM produtos WHERE codigo='13040'").fetchone()
        if p13040:
            estampas_13040 = [
                ("Estampa 4",  "estampa_04.jpg"),
                ("Estampa 5",  "estampa_05.jpg"),
                ("Estampa 6",  "estampa_06.jpg"),
                ("Estampa 8",  "estampa_08.jpg"),
                ("Estampa 9",  "estampa_09.jpg"),
                ("Estampa 10", "estampa_10.jpg"),
                ("Estampa 11", "estampa_11.jpg"),
                ("Estampa 17", "estampa_17.jpg"),
                ("Estampa 18", "estampa_18.jpg"),
                ("Estampa 21", "estampa_21.jpg"),
                ("Estampa 22", "estampa_22.jpg"),
                ("Estampa 23", "estampa_23.jpg"),
                ("Estampa 25", "estampa_25.jpg"),
                ("Estampa 26", "estampa_26.jpg"),
                ("Estampa 27", "estampa_27.jpg"),
                ("Estampa 28", "estampa_28.jpg"),
                ("Estampa 29", "estampa_29.jpg"),
                ("Estampa 30", "estampa_30.jpg"),
                ("Estampa 31", "estampa_31.jpg"),
                ("Estampa 32", "estampa_32.jpg"),
                ("Estampa 35", "estampa_35.jpg"),
                ("Estampa 36", "estampa_36.jpg"),
                ("Estampa 37", "estampa_37.jpg"),
                ("Estampa 38", "estampa_38.jpg"),
                ("Estampa 39", "estampa_39.jpg"),
                ("Estampa 40", "estampa_40.jpg"),
                ("Estampa 41", "estampa_41.jpg"),
                ("Estampa 42", "estampa_42.jpg"),
                ("Estampa 43", "estampa_43.jpg"),
                ("Estampa 44", "estampa_44.jpg"),
                ("Estampa 45", "estampa_45.jpg"),
                ("Estampa 46", "estampa_46.jpg"),
                ("Estampa 47", "estampa_47.jpg"),
                ("Estampa 48", "estampa_48.jpg"),
                ("Estampa 49", "estampa_49.jpg"),
            ]
            for cor, foto in estampas_13040:
                existing = con.execute(
                    "SELECT id FROM inventario_estoque WHERE produto_id=? AND cor=?",
                    (p13040["id"], cor)
                ).fetchone()
                if existing:
                    con.execute(
                        "UPDATE inventario_estoque SET foto_estampa=? WHERE id=?",
                        (foto, existing["id"])
                    )
                else:
                    con.execute(
                        "INSERT INTO inventario_estoque (produto_id, cor, foto_estampa) VALUES (?,?,?)",
                        (p13040["id"], cor, foto)
                    )
            con.commit()
    except Exception:
        pass

    # ── Multi-serviço por item de remessa ──────────────────────────────────────
    try:
        con.execute("""CREATE TABLE IF NOT EXISTS item_servicos_remessa (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            item_remessa_id INTEGER NOT NULL REFERENCES itens_remessa(id),
            servico_id INTEGER NOT NULL REFERENCES servicos(id),
            UNIQUE(item_remessa_id, servico_id)
        )""")
    except Exception:
        pass
    try:
        cols_ir = [r[1] for r in con.execute("PRAGMA table_info(itens_remessa)").fetchall()]
        if 'servico_id' in cols_ir:
            # Migrar servicos existentes
            con.execute("""INSERT OR IGNORE INTO item_servicos_remessa (item_remessa_id, servico_id)
                            SELECT id, servico_id FROM itens_remessa WHERE servico_id IS NOT NULL""")
            # Recriar itens_remessa sem servico_id
            con.execute("""CREATE TABLE itens_remessa_v2 (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                remessa_id INTEGER NOT NULL REFERENCES remessas(id),
                produto_id INTEGER NOT NULL REFERENCES produtos(id),
                cor_estampa_id INTEGER NOT NULL REFERENCES cores_estampas(id),
                qtd_enviada INTEGER NOT NULL,
                finalizada INTEGER NOT NULL DEFAULT 0,
                prioridade INTEGER
            )""")
            con.execute("""INSERT INTO itens_remessa_v2
                            SELECT id, remessa_id, produto_id, cor_estampa_id, qtd_enviada, finalizada, prioridade
                            FROM itens_remessa""")
            con.execute("DROP TABLE itens_remessa")
            con.execute("ALTER TABLE itens_remessa_v2 RENAME TO itens_remessa")
    except Exception:
        pass
    # ── Cronometragem de corte ────────────────────────────────────────────────
    try:
        con.execute("""CREATE TABLE IF NOT EXISTS cronometragem_corte (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            produto_id    INTEGER NOT NULL REFERENCES produtos(id) ON DELETE CASCADE,
            numero        INTEGER NOT NULL CHECK(numero IN (1,2,3)),
            tempo_horas   INTEGER DEFAULT 0,
            tempo_minutos INTEGER DEFAULT 0,
            qtd_cortada   INTEGER,
            num_pessoas   INTEGER,
            data_medicao  TEXT,
            nomes_pessoas TEXT,
            UNIQUE(produto_id, numero)
        )""")
    except Exception:
        pass
    for col, definition in [
        ("data_medicao",  "TEXT"),
        ("nomes_pessoas", "TEXT"),
        ("tempo_horas",   "INTEGER DEFAULT 0"),
        ("tempo_minutos", "INTEGER DEFAULT 0"),
        ("hora_inicio",   "TEXT"),
        ("hora_fim",      "TEXT"),
    ]:
        try:
            con.execute(f"ALTER TABLE cronometragem_corte ADD COLUMN {col} {definition}")
        except Exception:
            pass

    # ── Tabela de histórico de alterações ─────────────────────────────────────
    try:
        con.execute("""CREATE TABLE IF NOT EXISTS historico (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            tabela       TEXT NOT NULL,
            registro_id  INTEGER,
            descricao    TEXT NOT NULL,
            usuario_nome TEXT,
            data_hora    TEXT NOT NULL DEFAULT (datetime('now','localtime'))
        )""")
    except Exception:
        pass

    # ── Multi-lotes de pagamento por mês ──────────────────────────────────────
    # Remove UNIQUE(terceirizado_id, mes) para permitir múltiplos lotes por mês.
    # Também recria pagamentos_fechamento_retornos: o SQLite 3.26+ atualiza a FK
    # automaticamente ao renomear a tabela pai, então precisamos recriar a filha
    # para que a referência aponte para a nova pagamentos_fechamento.
    try:
        tbl_sql = con.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='pagamentos_fechamento'"
        ).fetchone()
        if tbl_sql and "UNIQUE(terceirizado_id" in tbl_sql[0]:
            con.execute("PRAGMA foreign_keys = OFF")
            con.execute("ALTER TABLE pagamentos_fechamento RENAME TO pagamentos_fechamento_old")
            con.execute("""CREATE TABLE pagamentos_fechamento (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                terceirizado_id INTEGER NOT NULL REFERENCES terceirizados(id),
                mes TEXT NOT NULL,
                data_pagamento TEXT NOT NULL
            )""")
            con.execute("INSERT INTO pagamentos_fechamento SELECT * FROM pagamentos_fechamento_old")
            # Recria a tabela filha para resetar a FK (que o SQLite atualizou para _old)
            con.execute("ALTER TABLE pagamentos_fechamento_retornos RENAME TO pagamentos_fechamento_retornos_old")
            con.execute("""CREATE TABLE pagamentos_fechamento_retornos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                pagamento_id INTEGER NOT NULL REFERENCES pagamentos_fechamento(id),
                retorno_id INTEGER NOT NULL REFERENCES retornos(id),
                UNIQUE(pagamento_id, retorno_id)
            )""")
            con.execute("INSERT INTO pagamentos_fechamento_retornos SELECT * FROM pagamentos_fechamento_retornos_old")
            con.execute("DROP TABLE pagamentos_fechamento_retornos_old")
            con.execute("DROP TABLE pagamentos_fechamento_old")
            con.execute("PRAGMA foreign_keys = ON")
            con.commit()
    except Exception:
        pass
    # ── Corrigir FK de pagamentos_fechamento_retornos (caso a migration acima
    #    já tenha rodado sem recriar a tabela filha, deixando a FK apontando para
    #    pagamentos_fechamento_old que não existe mais) ──────────────────────────
    try:
        pfr_sql = con.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='pagamentos_fechamento_retornos'"
        ).fetchone()
        if pfr_sql and "pagamentos_fechamento_old" in pfr_sql[0]:
            con.execute("PRAGMA foreign_keys = OFF")
            con.execute("ALTER TABLE pagamentos_fechamento_retornos RENAME TO pagamentos_fechamento_retornos_old")
            con.execute("""CREATE TABLE pagamentos_fechamento_retornos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                pagamento_id INTEGER NOT NULL REFERENCES pagamentos_fechamento(id),
                retorno_id INTEGER NOT NULL REFERENCES retornos(id),
                UNIQUE(pagamento_id, retorno_id)
            )""")
            con.execute("INSERT INTO pagamentos_fechamento_retornos SELECT * FROM pagamentos_fechamento_retornos_old")
            con.execute("DROP TABLE pagamentos_fechamento_retornos_old")
            con.execute("PRAGMA foreign_keys = ON")
            con.commit()
    except Exception:
        pass

    con.commit()
    con.close()


_migrar_banco()


def _backup_automatico():
    """Cria backup automático na inicialização se o último tiver mais de 23h."""
    BACKUP_DIR.mkdir(exist_ok=True)
    arquivos = sorted(BACKUP_DIR.glob("*.db"), key=lambda p: p.stat().st_mtime, reverse=True)
    if arquivos:
        horas = (datetime.now() - datetime.fromtimestamp(arquivos[0].stat().st_mtime)).total_seconds() / 3600
        if horas < 23:
            return
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    shutil.copy2(DB_PATH, BACKUP_DIR / f"controle_remessa_{timestamp}.db")


_backup_automatico()

ENDPOINTS_PUBLICOS = {"login", "logout", "primeiro_acesso", "static", "mobile_login"}

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "casa-sanchez-dev-only")
app.config['PERMANENT_SESSION_LIFETIME'] = timedelta(days=30)
app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'
csrf = CSRFProtect(app)

@app.template_filter('qty')
def qty_filter(value):
    """Formata quantidade sem zeros desnecessários: 1.000→1, 1.500→1.5, 0.330→0.33"""
    if value is None:
        return ''
    s = f"{float(value):.3f}".rstrip('0').rstrip('.')
    return s


def brdate(valor):
    """Converte uma data no padrão ISO (AAAA-MM-DD ou AAAA-MM) para o padrão Brasil."""
    if not valor:
        return valor
    partes = str(valor)[:10].split("-")
    if len(partes) == 3:
        ano, mes, dia = partes
        return f"{dia}/{mes}/{ano}"
    if len(partes) == 2:
        ano, mes = partes
        return f"{mes}/{ano}"
    return valor


app.jinja_env.filters["brdate"] = brdate


def brl(valor):
    """Formata número como moeda brasileira: 1300.5 → 1.300,50"""
    if valor is None:
        return "0,00"
    try:
        s = f"{float(valor):,.2f}"          # "1,300.50"
        return s.replace(",", "X").replace(".", ",").replace("X", ".")  # "1.300,50"
    except (ValueError, TypeError):
        return "0,00"


app.jinja_env.filters["brl"] = brl

def smart_num(v):
    if v is None:
        return ''
    if isinstance(v, float) and v.is_integer():
        return int(v)
    return v

app.jinja_env.filters["smart_num"] = smart_num


def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DB_PATH)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


def ordenar_cores(itens):
    """Ordena itens do inventário pela cor: A→Z (sem diferenciar acento/maiúscula)
    e números em ordem numérica (Estampa 4, 5, 10 — e não 10, 4, 5)."""
    def chave(item):
        txt = unicodedata.normalize("NFKD", item["cor"] or "")
        txt = "".join(c for c in txt if not unicodedata.combining(c)).casefold().strip()
        return [(0, int(p), "") if p.isdigit() else (1, 0, p) for p in re.split(r"(\d+)", txt) if p]
    return sorted(itens, key=chave)


@app.teardown_appcontext
def close_db(exception=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def registrar_historico(db, tabela, registro_id, descricao):
    usuario_nome = session.get("usuario_nome", "Sistema")
    db.execute(
        "INSERT INTO historico (tabela, registro_id, descricao, usuario_nome) VALUES (?, ?, ?, ?)",
        (tabela, registro_id, descricao, usuario_nome),
    )


def is_vendedor_restrito():
    """True se o usuário tem permissão 'vendedor' mas não é administrador."""
    return tem_permissao("vendedor") and not tem_permissao("gerenciar_usuarios")


def is_etiqueta_restrito():
    """True se o usuário tem apenas a permissão 'etiquetas'."""
    return tem_permissao("etiquetas") and not tem_permissao("gerenciar_usuarios")


def tem_permissao(chave):
    usuario_id = session.get("usuario_id")
    if not usuario_id:
        return False
    if "permissoes" not in g:
        db = get_db()
        rows = db.execute(
            "SELECT permissao FROM permissoes_usuario WHERE usuario_id = ?", (usuario_id,)
        ).fetchall()
        g.permissoes = {r["permissao"] for r in rows}
    if chave in g.permissoes:
        return True
    if chave == "gerenciar_usuarios":
        # Ninguém foi configurado com essa permissão ainda: libera pra não travar
        # o acesso à própria tela que concede as permissões.
        db = get_db()
        alguem_configurado = db.execute(
            "SELECT 1 FROM permissoes_usuario WHERE permissao = ? LIMIT 1", (chave,)
        ).fetchone()
        if alguem_configurado is None:
            return True
    return False


@app.context_processor
def injetar_permissoes():
    return {"tem_permissao": tem_permissao, "is_vendedor_restrito": is_vendedor_restrito}


@app.before_request
def exigir_login():
    if request.endpoint in ENDPOINTS_PUBLICOS or request.endpoint is None:
        return None
    db = get_db()
    existe_usuario = db.execute("SELECT 1 FROM usuarios LIMIT 1").fetchone() is not None
    if not existe_usuario:
        return redirect(url_for("primeiro_acesso"))
    if "usuario_id" not in session:
        if request.path.startswith("/m/"):
            return redirect(url_for("mobile_login", proximo=request.path))
        return redirect(url_for("login", proximo=request.path))
    # Vendedores restritos só acessam rotas de vendas e mobile vendas
    if is_vendedor_restrito():
        permitido = (
            request.path.startswith("/vendas")
            or request.path.startswith("/m/vendas")
            or request.path in ("/logout", "/login")
            or request.endpoint == "static"
        )
        if not permitido:
            return redirect(url_for("vendas_dashboard"))
    return None


# ---------------------------------------------------------------------------
# Autenticação
# ---------------------------------------------------------------------------

@app.route("/primeiro-acesso", methods=["GET", "POST"])
def primeiro_acesso():
    db = get_db()
    if db.execute("SELECT 1 FROM usuarios LIMIT 1").fetchone() is not None:
        return redirect(url_for("login"))
    if request.method == "POST":
        usuario = request.form.get("usuario", "").strip()
        senha = request.form.get("senha", "")
        confirmar_senha = request.form.get("confirmar_senha", "")
        if not usuario or not senha:
            flash("Informe usuário e senha.", "erro")
        elif senha != confirmar_senha:
            flash("As senhas não coincidem.", "erro")
        elif len(senha) < 4:
            flash("A senha deve ter pelo menos 4 caracteres.", "erro")
        else:
            cur = db.execute(
                "INSERT INTO usuarios (usuario, senha_hash, criado_em) VALUES (?, ?, ?)",
                (usuario, generate_password_hash(senha), date.today().isoformat()),
            )
            usuario_id = cur.lastrowid
            for chave, _ in PERMISSOES_DISPONIVEIS:
                db.execute(
                    "INSERT OR IGNORE INTO permissoes_usuario (usuario_id, permissao) VALUES (?, ?)",
                    (usuario_id, chave),
                )
            db.commit()
            flash("Usuário administrador criado com sucesso. Faça login para continuar.", "sucesso")
            return redirect(url_for("login"))
    return render_template("primeiro_acesso.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    db = get_db()
    if db.execute("SELECT 1 FROM usuarios LIMIT 1").fetchone() is None:
        return redirect(url_for("primeiro_acesso"))
    if request.method == "POST":
        usuario = request.form.get("usuario", "").strip()
        senha = request.form.get("senha", "")
        row = db.execute("SELECT * FROM usuarios WHERE usuario = ?", (usuario,)).fetchone()
        if row is None or not check_password_hash(row["senha_hash"], senha):
            flash("Usuário ou senha inválidos.", "erro")
        else:
            session.clear()
            session.permanent = True
            session["usuario_id"] = row["id"]
            session["usuario_nome"] = row["usuario"]
            proximo = request.form.get("proximo", "")
            if is_etiqueta_restrito():
                return redirect(url_for("etiquetas_index"))
            if is_vendedor_restrito():
                return redirect(url_for("vendas_dashboard"))
            destino = proximo if proximo.startswith("/") else url_for("dashboard")
            return redirect(destino)
    return render_template("login.html", proximo=request.args.get("proximo", ""))


@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return redirect(url_for("login"))


# ---------------------------------------------------------------------------
# Usuários do sistema
# ---------------------------------------------------------------------------

@app.route("/cadastros/usuarios")
def cadastros_usuarios():
    if not tem_permissao("gerenciar_usuarios"):
        flash("Você não tem permissão para acessar esta tela.", "erro")
        return redirect(url_for("dashboard"))
    db = get_db()
    usuarios = db.execute("SELECT id, usuario, criado_em FROM usuarios ORDER BY usuario").fetchall()
    permissoes_por_usuario = {}
    for u in usuarios:
        rows = db.execute(
            "SELECT permissao FROM permissoes_usuario WHERE usuario_id = ?", (u["id"],)
        ).fetchall()
        permissoes_por_usuario[u["id"]] = {r["permissao"] for r in rows}
    return render_template(
        "cadastro_usuarios.html", usuarios=usuarios,
        permissoes_disponiveis=PERMISSOES_DISPONIVEIS,
        permissoes_por_usuario=permissoes_por_usuario,
    )


@app.route("/cadastros/usuario", methods=["POST"])
def add_usuario():
    if not tem_permissao("gerenciar_usuarios"):
        flash("Você não tem permissão para esta ação.", "erro")
        return redirect(url_for("dashboard"))
    usuario = request.form.get("usuario", "").strip()
    senha = request.form.get("senha", "")
    if not usuario or not senha:
        flash("Informe usuário e senha.", "erro")
    elif len(senha) < 4:
        flash("A senha deve ter pelo menos 4 caracteres.", "erro")
    else:
        db = get_db()
        try:
            cur = db.execute(
                "INSERT INTO usuarios (usuario, senha_hash, criado_em) VALUES (?, ?, ?)",
                (usuario, generate_password_hash(senha), date.today().isoformat()),
            )
            usuario_id = cur.lastrowid
            permissoes_marcadas = request.form.getlist("permissao")
            for chave, _ in PERMISSOES_DISPONIVEIS:
                if chave in permissoes_marcadas:
                    db.execute(
                        "INSERT OR IGNORE INTO permissoes_usuario (usuario_id, permissao) VALUES (?, ?)",
                        (usuario_id, chave),
                    )
            db.commit()
        except sqlite3.IntegrityError:
            flash(f'Já existe um usuário com o nome "{usuario}".', "erro")
    return redirect(url_for("cadastros_usuarios"))


@app.route("/usuarios/<int:usuario_id>/permissoes", methods=["POST"])
def salvar_permissoes_usuario(usuario_id):
    if not tem_permissao("gerenciar_usuarios"):
        flash("Você não tem permissão para esta ação.", "erro")
        return redirect(url_for("dashboard"))
    db = get_db()
    usuario = db.execute("SELECT * FROM usuarios WHERE id = ?", (usuario_id,)).fetchone()
    if usuario is None:
        flash("Usuário não encontrado.", "erro")
        return redirect(url_for("cadastros_usuarios"))
    permissoes_marcadas = set(request.form.getlist("permissao"))
    db.execute("DELETE FROM permissoes_usuario WHERE usuario_id = ?", (usuario_id,))
    for chave, _ in PERMISSOES_DISPONIVEIS:
        if chave in permissoes_marcadas:
            db.execute(
                "INSERT INTO permissoes_usuario (usuario_id, permissao) VALUES (?, ?)",
                (usuario_id, chave),
            )
    db.commit()
    flash(f"Permissões de {usuario['usuario']} atualizadas.", "sucesso")
    return redirect(url_for("cadastros_usuarios"))


@app.route("/usuarios/<int:usuario_id>/senha", methods=["POST"])
def alterar_senha_usuario(usuario_id):
    if not tem_permissao("gerenciar_usuarios"):
        flash("Você não tem permissão para esta ação.", "erro")
        return redirect(url_for("dashboard"))
    db = get_db()
    usuario = db.execute("SELECT * FROM usuarios WHERE id = ?", (usuario_id,)).fetchone()
    if usuario is None:
        flash("Usuário não encontrado.", "erro")
        return redirect(url_for("cadastros_usuarios"))
    nova_senha = request.form.get("nova_senha", "")
    if len(nova_senha) < 4:
        flash("A senha deve ter pelo menos 4 caracteres.", "erro")
    else:
        db.execute(
            "UPDATE usuarios SET senha_hash = ? WHERE id = ?",
            (generate_password_hash(nova_senha), usuario_id),
        )
        db.commit()
        flash(f"Senha de {usuario['usuario']} alterada com sucesso.", "sucesso")
    return redirect(url_for("cadastros_usuarios"))


@app.route("/usuarios/<int:usuario_id>/excluir", methods=["POST"])
def excluir_usuario(usuario_id):
    if not tem_permissao("gerenciar_usuarios"):
        flash("Você não tem permissão para esta ação.", "erro")
        return redirect(url_for("dashboard"))
    db = get_db()
    total = db.execute("SELECT COUNT(*) AS n FROM usuarios").fetchone()["n"]
    if total <= 1:
        flash("Não é possível excluir: precisa existir ao menos um usuário no sistema.", "erro")
    elif usuario_id == session.get("usuario_id"):
        flash("Você não pode excluir o próprio usuário enquanto estiver logado com ele.", "erro")
    else:
        db.execute("DELETE FROM permissoes_usuario WHERE usuario_id = ?", (usuario_id,))
        db.execute("DELETE FROM usuarios WHERE id = ?", (usuario_id,))
        db.commit()
    return redirect(url_for("cadastros_usuarios"))


def init_db():
    conn = sqlite3.connect(DB_PATH)
    conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
    try:
        conn.execute("ALTER TABLE itens_remessa ADD COLUMN prioridade INTEGER")
    except sqlite3.OperationalError:
        pass
    try:
        conn.execute("ALTER TABLE cores_estampas ADD COLUMN produto_id INTEGER REFERENCES produtos(id)")
    except sqlite3.OperationalError:
        pass
    try:
        conn.execute("""CREATE TABLE IF NOT EXISTS catalogo_cores (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            descricao TEXT NOT NULL UNIQUE
        )""")
    except sqlite3.OperationalError:
        pass
    try:
        conn.execute("ALTER TABLE servicos ADD COLUMN valor_sem_registro REAL NOT NULL DEFAULT 0")
    except sqlite3.OperationalError:
        pass
    try:
        conn.execute("ALTER TABLE servicos RENAME COLUMN valor TO valor_com_registro")
    except sqlite3.OperationalError:
        pass
    try:
        conn.execute("ALTER TABLE terceirizados ADD COLUMN registrado INTEGER NOT NULL DEFAULT 1")
    except sqlite3.OperationalError:
        pass
    try:
        conn.execute("""CREATE TABLE IF NOT EXISTS catalogo_servicos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            descricao TEXT NOT NULL UNIQUE
        )""")
    except sqlite3.OperationalError:
        pass
    try:
        conn.execute("ALTER TABLE remessas ADD COLUMN observacao TEXT NOT NULL DEFAULT ''")
    except sqlite3.OperationalError:
        pass
    try:
        conn.execute("ALTER TABLE retornos ADD COLUMN observacao TEXT NOT NULL DEFAULT ''")
    except sqlite3.OperationalError:
        pass
    conn.commit()
    conn.close()


def qtd_retornada(db, item_remessa_id):
    """Soma o retornado deste item de remessa específico (Produto+Cor/Estampa+Serviço)."""
    row = db.execute(
        "SELECT COALESCE(SUM(qtd_retornada), 0) AS total FROM itens_retorno WHERE item_remessa_id = ?",
        (item_remessa_id,),
    ).fetchone()
    return row["total"]


def proximo_numero(db, tabela, coluna="numero"):
    row = db.execute(f"SELECT COALESCE(MAX({coluna}), 0) + 1 AS proximo FROM {tabela}").fetchone()
    return row["proximo"]


def proximo_codigo(db, tabela, prefixo):
    rows = db.execute(f"SELECT codigo FROM {tabela}").fetchall()
    maior = 0
    for r in rows:
        codigo = r["codigo"] or ""
        if codigo.startswith(prefixo + "-"):
            try:
                maior = max(maior, int(codigo.split("-")[1]))
            except (IndexError, ValueError):
                pass
    return f"{prefixo}-{maior + 1:04d}"


def mes_pago(db, terceirizado_id, mes):
    row = db.execute(
        "SELECT 1 FROM pagamentos_fechamento WHERE terceirizado_id = ? AND mes = ?",
        (terceirizado_id, mes),
    ).fetchone()
    return row is not None


def retorno_pago(db, retorno_id):
    """Um retorno é considerado pago somente se foi incluído no instantâneo de algum
    pagamento já confirmado (não basta estar no mesmo mês calendário de um pagamento)."""
    row = db.execute(
        "SELECT 1 FROM pagamentos_fechamento_retornos WHERE retorno_id = ?", (retorno_id,)
    ).fetchone()
    return row is not None


def item_tem_retorno_pago(db, item_remessa_id):
    """Verifica se algum retorno já pago está vinculado a este item de remessa específico."""
    retorno_ids = [
        r["retorno_id"]
        for r in db.execute(
            "SELECT DISTINCT retorno_id FROM itens_retorno WHERE item_remessa_id = ?", (item_remessa_id,)
        ).fetchall()
    ]
    return any(retorno_pago(db, rid) for rid in retorno_ids)


def remessa_tem_retorno_pago(db, remessa_id):
    item_ids = [r["id"] for r in db.execute("SELECT id FROM itens_remessa WHERE remessa_id = ?", (remessa_id,)).fetchall()]
    return any(item_tem_retorno_pago(db, item_id) for item_id in item_ids)


def remessa_paga(db, remessa_id):
    """Uma remessa só é considerada paga quando todos os seus itens estiverem com saldo
    zerado e todos os retornos vinculados a eles já tiverem sido pagos."""
    itens = db.execute("SELECT id, qtd_enviada FROM itens_remessa WHERE remessa_id = ?", (remessa_id,)).fetchall()
    if not itens:
        return False
    for item in itens:
        if item["qtd_enviada"] - qtd_retornada(db, item["id"]) > 0:
            return False
        retorno_ids = [
            r["retorno_id"]
            for r in db.execute(
                "SELECT DISTINCT retorno_id FROM itens_retorno WHERE item_remessa_id = ?", (item["id"],)
            ).fetchall()
        ]
        if not retorno_ids or any(not retorno_pago(db, rid) for rid in retorno_ids):
            return False
    return True


def recalcular_finalizada(db, item_remessa_id):
    item = db.execute("SELECT qtd_enviada FROM itens_remessa WHERE id = ?", (item_remessa_id,)).fetchone()
    if item is None:
        return
    retornado = qtd_retornada(db, item_remessa_id)
    finalizada = 1 if retornado >= item["qtd_enviada"] else 0
    db.execute("UPDATE itens_remessa SET finalizada = ? WHERE id = ?", (finalizada, item_remessa_id))


# ---------------------------------------------------------------------------
# Dashboard
# ---------------------------------------------------------------------------

@app.route("/")
def dashboard():
    db = get_db()
    filtro_data_inicio = request.args.get("filtro_data_inicio", "").strip()
    filtro_data_fim = request.args.get("filtro_data_fim", "").strip()
    hoje_date = date.today()

    query = """SELECT itens_remessa.id, itens_remessa.remessa_id, itens_remessa.produto_id, itens_remessa.qtd_enviada,
                  itens_remessa.previsao_entrega,
                  remessas.terceirizado_id AS terceirizado_id,
                  produtos.codigo AS produto_codigo, produtos.descricao AS produto_descricao,
                  COALESCE(SUM(CASE WHEN terceirizados.registrado = 1
                                    THEN servicos.valor_com_registro
                                    ELSE servicos.valor_sem_registro END), 0) AS valor_unitario
           FROM itens_remessa
           JOIN remessas ON remessas.id = itens_remessa.remessa_id
           JOIN produtos ON produtos.id = itens_remessa.produto_id
           JOIN terceirizados ON terceirizados.id = remessas.terceirizado_id
           LEFT JOIN item_servicos_remessa ON item_servicos_remessa.item_remessa_id = itens_remessa.id
           LEFT JOIN servicos ON servicos.id = item_servicos_remessa.servico_id
           WHERE 1=1"""
    params = []
    if filtro_data_inicio:
        query += " AND remessas.data_envio >= ?"
        params.append(filtro_data_inicio)
    if filtro_data_fim:
        query += " AND remessas.data_envio <= ?"
        params.append(filtro_data_fim)
    query += " GROUP BY itens_remessa.id"
    itens = db.execute(query, params).fetchall()

    remessas_ativas_ids = set()
    retornado_por_terceirizado = {}
    retornado_por_produto = {}
    enviado_por_terceirizado = {}
    enviado_por_produto = {}
    produto_info = {}
    hoje_str = hoje_date.isoformat()
    itens_prazo_vencido = 0
    valor_total_a_pagar = 0.0
    for i in itens:
        retornado = qtd_retornada(db, i["id"])
        pendente_item = i["qtd_enviada"] - retornado
        if pendente_item > 0:
            remessas_ativas_ids.add(i["remessa_id"])
            valor_total_a_pagar += pendente_item * (i["valor_unitario"] or 0)
            if i["previsao_entrega"] and i["previsao_entrega"] < hoje_str:
                itens_prazo_vencido += 1
        retornado_por_terceirizado[i["terceirizado_id"]] = retornado_por_terceirizado.get(i["terceirizado_id"], 0) + retornado
        retornado_por_produto[i["produto_id"]] = retornado_por_produto.get(i["produto_id"], 0) + retornado
        enviado_por_terceirizado[i["terceirizado_id"]] = enviado_por_terceirizado.get(i["terceirizado_id"], 0) + i["qtd_enviada"]
        enviado_por_produto[i["produto_id"]] = enviado_por_produto.get(i["produto_id"], 0) + i["qtd_enviada"]
        produto_info[i["produto_id"]] = (i["produto_codigo"], i["produto_descricao"])
    remessas_ativas = len(remessas_ativas_ids)

    # Alerta: remessas com itens pendentes há mais de 30 dias
    todas_remessas = db.execute(
        """SELECT remessas.id, remessas.numero, remessas.data_envio, terceirizados.nome AS terceirizado_nome
           FROM remessas JOIN terceirizados ON terceirizados.id = remessas.terceirizado_id
           ORDER BY remessas.data_envio""",
    ).fetchall()
    remessas_alerta = []
    for r in todas_remessas:
        try:
            data_envio = date.fromisoformat(r["data_envio"])
            dias = (hoje_date - data_envio).days
        except (ValueError, TypeError):
            continue
        if dias <= 30:
            continue
        itens_r = db.execute(
            "SELECT id, qtd_enviada FROM itens_remessa WHERE remessa_id = ?", (r["id"],)
        ).fetchall()
        tem_pendente = any(qtd_retornada(db, i["id"]) < i["qtd_enviada"] for i in itens_r)
        if tem_pendente:
            remessas_alerta.append({"id": r["id"], "numero": r["numero"],
                                    "terceirizado_nome": r["terceirizado_nome"],
                                    "data_envio": r["data_envio"], "dias": dias})

    terceirizados = db.execute("SELECT * FROM terceirizados ORDER BY nome").fetchall()
    saldo_por_terceirizado = []
    for t in terceirizados:
        enviado = enviado_por_terceirizado.get(t["id"], 0)
        retornado = retornado_por_terceirizado.get(t["id"], 0)
        pendente = enviado - retornado
        if pendente <= 0:
            continue
        saldo_por_terceirizado.append(
            {"id": t["id"], "nome": t["nome"], "enviado": enviado, "retornado": retornado, "pendente": pendente}
        )
    terceirizados_com_pendencia = len(saldo_por_terceirizado)

    saldo_por_produto = []
    for produto_id, (codigo, descricao) in produto_info.items():
        enviado = enviado_por_produto.get(produto_id, 0)
        retornado = retornado_por_produto.get(produto_id, 0)
        pendente = enviado - retornado
        if pendente <= 0:
            continue
        saldo_por_produto.append(
            {"id": produto_id, "codigo": codigo, "descricao": descricao, "enviado": enviado, "retornado": retornado, "pendente": pendente}
        )
    saldo_por_produto.sort(key=lambda s: s["codigo"])

    return render_template(
        "dashboard.html",
        remessas_ativas=remessas_ativas,
        terceirizados_com_pendencia=terceirizados_com_pendencia,
        itens_prazo_vencido=itens_prazo_vencido,
        valor_total_a_pagar=valor_total_a_pagar,
        saldo_por_terceirizado=saldo_por_terceirizado,
        saldo_por_produto=saldo_por_produto,
        remessas_alerta=remessas_alerta,
        filtro_data_inicio=filtro_data_inicio,
        filtro_data_fim=filtro_data_fim,
    )


# ---------------------------------------------------------------------------
# Mobile — rotas /m/
# ---------------------------------------------------------------------------

@app.route("/m/login", methods=["GET", "POST"])
def mobile_login():
    db = get_db()
    if db.execute("SELECT 1 FROM usuarios LIMIT 1").fetchone() is None:
        return redirect(url_for("primeiro_acesso"))
    if request.method == "POST":
        usuario = request.form.get("usuario", "").strip()
        senha = request.form.get("senha", "")
        row = db.execute("SELECT * FROM usuarios WHERE usuario = ?", (usuario,)).fetchone()
        if row is None or not check_password_hash(row["senha_hash"], senha):
            flash("Usuário ou senha inválidos.", "erro")
        else:
            session.clear()
            session.permanent = True
            session["usuario_id"] = row["id"]
            session["usuario_nome"] = row["usuario"]
            proximo = request.form.get("proximo", "")
            if is_vendedor_restrito():
                return redirect(url_for("m_vendas_dashboard"))
            destino = proximo if proximo.startswith("/m/") else url_for("mobile_dashboard")
            return redirect(destino)
    return render_template("mobile/login.html", proximo=request.args.get("proximo", ""))


@app.route("/m/")
def mobile_dashboard():
    db = get_db()
    itens = db.execute(
        """SELECT itens_remessa.id, itens_remessa.produto_id, itens_remessa.qtd_enviada,
                  remessas.terceirizado_id,
                  produtos.codigo AS produto_codigo, produtos.descricao AS produto_descricao
           FROM itens_remessa
           JOIN remessas ON remessas.id = itens_remessa.remessa_id
           JOIN produtos ON produtos.id = itens_remessa.produto_id"""
    ).fetchall()
    enviado_por_terceirizado = {}
    retornado_por_terceirizado = {}
    enviado_por_produto = {}
    retornado_por_produto = {}
    produto_info = {}
    for i in itens:
        r = qtd_retornada(db, i["id"])
        tid = i["terceirizado_id"]
        pid = i["produto_id"]
        enviado_por_terceirizado[tid] = enviado_por_terceirizado.get(tid, 0) + i["qtd_enviada"]
        retornado_por_terceirizado[tid] = retornado_por_terceirizado.get(tid, 0) + r
        enviado_por_produto[pid] = enviado_por_produto.get(pid, 0) + i["qtd_enviada"]
        retornado_por_produto[pid] = retornado_por_produto.get(pid, 0) + r
        produto_info[pid] = (i["produto_codigo"], i["produto_descricao"])
    terceirizados = db.execute("SELECT * FROM terceirizados ORDER BY nome").fetchall()
    saldo_por_terceirizado = []
    for t in terceirizados:
        pendente = enviado_por_terceirizado.get(t["id"], 0) - retornado_por_terceirizado.get(t["id"], 0)
        if pendente <= 0:
            continue
        saldo_por_terceirizado.append({"id": t["id"], "nome": t["nome"], "pendente": pendente})
    saldo_por_produto = []
    for pid, (codigo, descricao) in produto_info.items():
        pendente = enviado_por_produto.get(pid, 0) - retornado_por_produto.get(pid, 0)
        if pendente <= 0:
            continue
        saldo_por_produto.append({"id": pid, "codigo": codigo, "descricao": descricao, "pendente": pendente})
    saldo_por_produto.sort(key=lambda s: s["codigo"])
    return render_template("mobile/dashboard.html",
                           saldo_por_terceirizado=saldo_por_terceirizado,
                           saldo_por_produto=saldo_por_produto)


@app.route("/m/produto/<int:produto_id>")
def mobile_produto_ver(produto_id):
    db = get_db()
    produto = db.execute("SELECT * FROM produtos WHERE id = ?", (produto_id,)).fetchone()
    if produto is None:
        return redirect(url_for("mobile_dashboard"))
    itens = db.execute(
        """SELECT itens_remessa.id, itens_remessa.qtd_enviada,
                  remessas.terceirizado_id AS terceirizado_id, terceirizados.nome AS terceirizado_nome
           FROM itens_remessa
           JOIN remessas ON remessas.id = itens_remessa.remessa_id
           JOIN terceirizados ON terceirizados.id = remessas.terceirizado_id
           WHERE itens_remessa.produto_id = ?""",
        (produto_id,),
    ).fetchall()
    enviado_por_terceirizado = {}
    retornado_por_terceirizado = {}
    nome_por_terceirizado = {}
    for i in itens:
        tid = i["terceirizado_id"]
        r = qtd_retornada(db, i["id"])
        enviado_por_terceirizado[tid] = enviado_por_terceirizado.get(tid, 0) + i["qtd_enviada"]
        retornado_por_terceirizado[tid] = retornado_por_terceirizado.get(tid, 0) + r
        nome_por_terceirizado[tid] = i["terceirizado_nome"]
    pendente_por_terceirizado = []
    for tid, nome in nome_por_terceirizado.items():
        pendente = enviado_por_terceirizado.get(tid, 0) - retornado_por_terceirizado.get(tid, 0)
        if pendente <= 0:
            continue
        pendente_por_terceirizado.append({"id": tid, "nome": nome,
                                          "enviado": enviado_por_terceirizado[tid],
                                          "retornado": retornado_por_terceirizado[tid],
                                          "pendente": pendente})
    pendente_por_terceirizado.sort(key=lambda x: x["nome"])
    return render_template("mobile/produto_ver.html", produto=produto,
                           pendente_por_terceirizado=pendente_por_terceirizado)


@app.route("/m/inventario/")
def mobile_inventario_lista():
    db = get_db()
    produtos = db.execute("SELECT * FROM produtos ORDER BY descricao COLLATE NOCASE").fetchall()
    ids_com_inv = set(
        r["produto_id"] for r in
        db.execute("SELECT DISTINCT produto_id FROM inventario_estoque").fetchall()
    )
    lista = []
    for p in produtos:
        d = dict(p)
        d["tem_inv"] = p["id"] in ids_com_inv
        lista.append(d)
    return render_template("mobile/inventario_lista.html", produtos=lista)


@app.route("/m/inventario/<int:produto_id>")
def mobile_inventario_produto(produto_id):
    db = get_db()
    produto = db.execute("SELECT * FROM produtos WHERE id = ?", (produto_id,)).fetchone()
    if produto is None:
        return redirect(url_for("mobile_inventario_lista"))
    itens = ordenar_cores(db.execute(
        "SELECT * FROM inventario_estoque WHERE produto_id=?",
        (produto_id,)
    ).fetchall())
    return render_template("mobile/inventario_produto.html", produto=produto, itens=itens)


@app.route("/m/inventario/<int:produto_id>/salvar-linha", methods=["POST"])
def mobile_inventario_salvar_linha(produto_id):
    db = get_db()
    data = request.get_json(force=True, silent=True)
    if not data:
        return jsonify({"ok": False, "erro": "Dados inválidos"}), 400
    inv_id = data.get("inv_id")
    if not inv_id:
        return jsonify({"ok": False, "erro": "ID inválido"}), 400
    def vint(v): return int(v) if v is not None and str(v).strip().lstrip('-').isdigit() else None
    def vstr(v): return str(v).strip() if v else None
    def vcort(v):
        val = str(v).strip().upper().replace(" ", "") if v else ""
        return val or None
    db.execute(
        """UPDATE inventario_estoque SET
            est_atual=?, est_min=?, est_max=?, costureira_1=?, costureira_2=?,
            cortado=?, est_tecido_pcs=?, ref_fornecedor=?, fornecedor=?
           WHERE id=? AND produto_id=?""",
        (vint(data.get("est_atual")), vint(data.get("est_min")), vint(data.get("est_max")),
         vstr(data.get("costureira_1")), vstr(data.get("costureira_2")),
         vcort(data.get("cortado")), vint(data.get("est_tecido_pcs")),
         vstr(data.get("ref_fornecedor")), vstr(data.get("fornecedor")),
         inv_id, produto_id)
    )
    db.commit()
    return jsonify({"ok": True})


@app.route("/m/inventario/<int:produto_id>/salvar", methods=["POST"])
def mobile_inventario_salvar(produto_id):
    db = get_db()
    ids       = request.form.getlist("inv_id")
    est_atuas = request.form.getlist("est_atual")
    est_mins  = request.form.getlist("est_min")
    est_maxs  = request.form.getlist("est_max")
    cost1s    = request.form.getlist("costureira_1")
    cost2s    = request.form.getlist("costureira_2")
    corts     = request.form.getlist("cortado")
    tecidos   = request.form.getlist("est_tecido_pcs")
    refs      = request.form.getlist("ref_fornecedor")
    forns     = request.form.getlist("fornecedor")

    def vint(v): return int(v) if str(v).strip().lstrip('-').isdigit() else None
    def vstr(v): return str(v).strip() or None
    def vcort(v):
        val = str(v).strip().upper().replace(" ", "") if v else ""
        return val or None

    for i, inv_id in enumerate(ids):
        try:
            db.execute(
                """UPDATE inventario_estoque SET
                    est_atual=?, est_min=?, est_max=?,
                    costureira_1=?, costureira_2=?,
                    cortado=?, est_tecido_pcs=?, ref_fornecedor=?, fornecedor=?
                   WHERE id=? AND produto_id=?""",
                (vint(est_atuas[i]), vint(est_mins[i]), vint(est_maxs[i]),
                 vstr(cost1s[i]), vstr(cost2s[i]),
                 vcort(corts[i]), vint(tecidos[i]),
                 vstr(refs[i]), vstr(forns[i]),
                 inv_id, produto_id)
            )
        except Exception:
            pass
    db.commit()
    return redirect(url_for("mobile_inventario_produto", produto_id=produto_id))


@app.route("/m/terceirizado/<int:terceirizado_id>")
def mobile_terceirizado_ver(terceirizado_id):
    db = get_db()
    destaque_id = request.args.get("destaque", type=int)
    terceirizado = db.execute("SELECT * FROM terceirizados WHERE id = ?", (terceirizado_id,)).fetchone()
    if terceirizado is None:
        return redirect(url_for("mobile_dashboard"))
    if destaque_id:
        rows = db.execute(
            """SELECT itens_remessa.*, remessas.numero AS numero, remessas.data_envio AS data_envio,
                      remessas.observacao AS observacao,
                      produtos.descricao AS produto_descricao, cores_estampas.descricao AS cor_descricao
               FROM itens_remessa
               JOIN remessas ON remessas.id = itens_remessa.remessa_id
               JOIN produtos ON produtos.id = itens_remessa.produto_id
               JOIN cores_estampas ON cores_estampas.id = itens_remessa.cor_estampa_id
               WHERE remessas.terceirizado_id = ?
                 AND remessas.id IN (
                     SELECT remessa_id FROM itens_remessa WHERE produto_id = ?
                 )
               ORDER BY remessas.numero DESC, itens_remessa.id""",
            (terceirizado_id, destaque_id),
        ).fetchall()
    else:
        rows = db.execute(
            """SELECT itens_remessa.*, remessas.numero AS numero, remessas.data_envio AS data_envio,
                      remessas.observacao AS observacao,
                      produtos.descricao AS produto_descricao, cores_estampas.descricao AS cor_descricao
               FROM itens_remessa
               JOIN remessas ON remessas.id = itens_remessa.remessa_id
               JOIN produtos ON produtos.id = itens_remessa.produto_id
               JOIN cores_estampas ON cores_estampas.id = itens_remessa.cor_estampa_id
               WHERE remessas.terceirizado_id = ? ORDER BY remessas.numero DESC, itens_remessa.id""",
            (terceirizado_id,),
        ).fetchall()
    remessas_map = {}
    for row in rows:
        num = row["numero"]
        if num not in remessas_map:
            remessas_map[num] = {"numero": num, "data_envio": row["data_envio"],
                                 "observacao": row["observacao"], "itens": []}
        retornado = qtd_retornada(db, row["id"])
        remessas_map[num]["itens"].append({**dict(row), "qtd_retornada": retornado,
                                           "pendente": row["qtd_enviada"] - retornado})
    remessas_filtradas = {num: rem for num, rem in remessas_map.items()
                          if any(i["pendente"] > 0 for i in rem["itens"])}
    voltar_url = request.args.get("voltar", "/m/")
    from_dashboard = voltar_url in ("/", "/m/")
    return render_template("mobile/terceirizado_ver.html",
                           terceirizado=terceirizado,
                           remessas_agrupadas=list(remessas_filtradas.values()),
                           destaque_id=destaque_id,
                           voltar_url=voltar_url,
                           from_dashboard=from_dashboard)


# ---------------------------------------------------------------------------
# Cadastros — Terceirizados
# ---------------------------------------------------------------------------

@app.route("/cadastros")
def cadastros():
    return redirect(url_for("cadastros_terceirizados"))


@app.route("/cadastros/terceirizados")
def cadastros_terceirizados():
    db = get_db()
    terceirizados = db.execute("SELECT * FROM terceirizados ORDER BY nome").fetchall()
    return render_template("cadastro_terceirizados.html", terceirizados=terceirizados)


@app.route("/cadastros/terceirizado", methods=["POST"])
def add_terceirizado():
    nome = request.form.get("nome", "").strip()
    telefone = request.form.get("telefone", "").strip()
    registrado = 1 if request.form.get("registrado") == "1" else 0
    if nome:
        db = get_db()
        codigo = proximo_codigo(db, "terceirizados", "T")
        try:
            db.execute(
                "INSERT INTO terceirizados (codigo, nome, telefone, registrado) VALUES (?, ?, ?, ?)",
                (codigo, nome, telefone, registrado),
            )
            db.commit()
        except sqlite3.IntegrityError:
            flash(f'Já existe um terceirizado cadastrado com o nome "{nome}".', "erro")
    return redirect(url_for("cadastros_terceirizados"))


@app.route("/terceirizados/<int:terceirizado_id>")
def ver_terceirizado(terceirizado_id):
    db = get_db()
    destaque_id = request.args.get("destaque", type=int)
    terceirizado = db.execute("SELECT * FROM terceirizados WHERE id = ?", (terceirizado_id,)).fetchone()
    if terceirizado is None:
        flash("Terceirizado não encontrado.", "erro")
        return redirect(url_for("cadastros_terceirizados"))
    remessas_do = db.execute(
        """SELECT itens_remessa.*, remessas.numero AS numero, remessas.data_envio AS data_envio,
                  remessas.observacao AS observacao,
                  produtos.descricao AS produto_descricao, cores_estampas.descricao AS cor_descricao
           FROM itens_remessa
           JOIN remessas ON remessas.id = itens_remessa.remessa_id
           JOIN produtos ON produtos.id = itens_remessa.produto_id
           JOIN cores_estampas ON cores_estampas.id = itens_remessa.cor_estampa_id
           WHERE remessas.terceirizado_id = ? ORDER BY remessas.numero DESC""",
        (terceirizado_id,),
    ).fetchall()
    remessas_view = []
    for item in remessas_do:
        retornado = qtd_retornada(db, item["id"])
        pendente = item["qtd_enviada"] - retornado
        remessas_view.append({**dict(item), "qtd_retornada": retornado, "pendente": pendente})
    numeros_com_pendencia = {i["numero"] for i in remessas_view if i["pendente"] > 0}
    remessas_view = [i for i in remessas_view if i["numero"] in numeros_com_pendencia]
    voltar_url = request.args.get("voltar", "/cadastros/terceirizados")
    from_dashboard = voltar_url in ("/", "/m/")
    return render_template("terceirizado_ver.html", terceirizado=terceirizado, remessas=remessas_view,
                           destaque_id=destaque_id, voltar_url=voltar_url, from_dashboard=from_dashboard)


@app.route("/terceirizados/<int:terceirizado_id>/editar", methods=["GET", "POST"])
def editar_terceirizado(terceirizado_id):
    db = get_db()
    terceirizado = db.execute("SELECT * FROM terceirizados WHERE id = ?", (terceirizado_id,)).fetchone()
    if terceirizado is None:
        flash("Terceirizado não encontrado.", "erro")
        return redirect(url_for("cadastros_terceirizados"))
    if request.method == "POST":
        nome = request.form.get("nome", "").strip()
        telefone = request.form.get("telefone", "").strip()
        registrado = 1 if request.form.get("registrado") == "1" else 0
        if nome:
            try:
                db.execute(
                    "UPDATE terceirizados SET nome = ?, telefone = ?, registrado = ? WHERE id = ?",
                    (nome, telefone, registrado, terceirizado_id),
                )
                db.commit()
                return redirect(url_for("cadastros_terceirizados"))
            except sqlite3.IntegrityError:
                flash(f'Já existe um terceirizado cadastrado com o nome "{nome}".', "erro")
    return render_template("terceirizado_editar.html", terceirizado=terceirizado)


@app.route("/terceirizados/<int:terceirizado_id>/excluir", methods=["POST"])
def excluir_terceirizado(terceirizado_id):
    db = get_db()
    em_uso = db.execute(
        "SELECT COUNT(*) AS n FROM remessas WHERE terceirizado_id = ?", (terceirizado_id,)
    ).fetchone()["n"]
    if em_uso > 0:
        flash("Não é possível excluir: este terceirizado já tem remessas registradas.", "erro")
    else:
        db.execute("DELETE FROM terceirizados WHERE id = ?", (terceirizado_id,))
        db.commit()
    return redirect(url_for("cadastros_terceirizados"))


# ---------------------------------------------------------------------------
# Cadastros — Produtos
# ---------------------------------------------------------------------------

@app.route("/cadastros/produtos")
def cadastros_produtos():
    db = get_db()
    produtos = db.execute("SELECT * FROM produtos ORDER BY descricao").fetchall()
    return render_template("cadastro_produtos.html", produtos=produtos)


@app.route("/cadastros/produto", methods=["POST"])
def add_produto():
    codigo = request.form.get("codigo", "").strip()
    descricao = request.form.get("descricao", "").strip()
    if codigo and descricao:
        try:
            get_db().execute(
                "INSERT INTO produtos (codigo, descricao) VALUES (?, ?)",
                (codigo, descricao),
            )
            get_db().commit()
        except sqlite3.IntegrityError:
            flash(f'Já existe um produto cadastrado com o código "{codigo}".', "erro")
    return redirect(url_for("cadastros_produtos"))


@app.route("/produtos/<int:produto_id>")
def ver_produto(produto_id):
    db = get_db()
    produto = db.execute("SELECT * FROM produtos WHERE id = ?", (produto_id,)).fetchone()
    if produto is None:
        flash("Produto não encontrado.", "erro")
        return redirect(url_for("cadastros_produtos"))
    servicos_do = db.execute("SELECT * FROM servicos WHERE produto_id = ?", (produto_id,)).fetchall()

    itens = db.execute(
        """SELECT itens_remessa.id, itens_remessa.qtd_enviada,
                  remessas.terceirizado_id AS terceirizado_id, terceirizados.nome AS terceirizado_nome
           FROM itens_remessa
           JOIN remessas ON remessas.id = itens_remessa.remessa_id
           JOIN terceirizados ON terceirizados.id = remessas.terceirizado_id
           WHERE itens_remessa.produto_id = ?""",
        (produto_id,),
    ).fetchall()

    enviado_por_terceirizado = {}
    retornado_por_terceirizado = {}
    nome_por_terceirizado = {}
    for i in itens:
        tid = i["terceirizado_id"]
        retornado = qtd_retornada(db, i["id"])
        enviado_por_terceirizado[tid] = enviado_por_terceirizado.get(tid, 0) + i["qtd_enviada"]
        retornado_por_terceirizado[tid] = retornado_por_terceirizado.get(tid, 0) + retornado
        nome_por_terceirizado[tid] = i["terceirizado_nome"]

    pendente_por_terceirizado = []
    for tid, nome in nome_por_terceirizado.items():
        enviado = enviado_por_terceirizado.get(tid, 0)
        retornado = retornado_por_terceirizado.get(tid, 0)
        pendente = enviado - retornado
        if pendente <= 0:
            continue
        pendente_por_terceirizado.append(
            {"id": tid, "nome": nome, "enviado": enviado, "retornado": retornado, "pendente": pendente}
        )
    pendente_por_terceirizado.sort(key=lambda x: x["nome"])

    tem_plano = db.execute(
        "SELECT 1 FROM planos_corte WHERE produto_id = ? LIMIT 1", (produto_id,)
    ).fetchone() is not None
    tem_composicao = db.execute(
        "SELECT 1 FROM produto_composicao WHERE produto_id = ? LIMIT 1", (produto_id,)
    ).fetchone() is not None

    from_dashboard = request.args.get("from") == "dashboard"
    return render_template(
        "produto_ver.html",
        produto=produto,
        servicos=servicos_do,
        pendente_por_terceirizado=pendente_por_terceirizado,
        tem_plano=tem_plano,
        tem_composicao=tem_composicao,
        from_dashboard=from_dashboard,
    )


@app.route("/produtos/<int:produto_id>/inventario", methods=["GET", "POST"])
def inventario_estoque(produto_id):
    db = get_db()
    produto = db.execute("SELECT * FROM produtos WHERE id = ?", (produto_id,)).fetchone()
    if produto is None:
        flash("Produto não encontrado.", "erro")
        return redirect(url_for("cadastros_produtos"))

    if request.method == "POST":
        acao = request.form.get("acao", "")

        if acao == "salvar":
            ids       = request.form.getlist("inv_id")
            cores     = request.form.getlist("cor")
            viess     = request.form.getlist("vies")
            est_atuas = request.form.getlist("est_atual")
            est_mins  = request.form.getlist("est_min")
            est_maxs  = request.form.getlist("est_max")
            cost1s    = request.form.getlist("costureira_1")
            cost2s    = request.form.getlist("costureira_2")
            corts     = request.form.getlist("cortado")
            tecidos   = request.form.getlist("est_tecido_pcs")
            refs      = request.form.getlist("ref_fornecedor")
            forns     = request.form.getlist("fornecedor")

            def vint(v): return int(v) if str(v).strip().lstrip('-').isdigit() else None
            def vstr(v): return str(v).strip() or None
            def vcort(v):
                val = str(v).strip().upper().replace(" ", "")
                return val if val else None
            for i, inv_id in enumerate(ids):
                try:
                    db.execute(
                        """UPDATE inventario_estoque SET
                            cor=?, vies=?, est_atual=?, est_min=?, est_max=?,
                            costureira_1=?, costureira_2=?,
                            cortado=?, est_tecido_pcs=?, ref_fornecedor=?, fornecedor=?
                           WHERE id=? AND produto_id=?""",
                        (vstr(cores[i]), vstr(viess[i]) if i < len(viess) else None,
                         vint(est_atuas[i]), vint(est_mins[i]), vint(est_maxs[i]),
                         vstr(cost1s[i]), vstr(cost2s[i]),
                         vcort(corts[i]), vint(tecidos[i]),
                         vstr(refs[i]), vstr(forns[i]),
                         inv_id, produto_id)
                    )
                except Exception:
                    pass
            db.commit()
            flash("Inventário salvo com sucesso.", "ok")

        elif acao == "adicionar":
            cor_nova = request.form.get("nova_cor", "").strip().upper()
            if cor_nova:
                try:
                    db.execute(
                        "INSERT INTO inventario_estoque (produto_id, cor) VALUES (?, ?)",
                        (produto_id, cor_nova)
                    )
                    db.commit()
                except Exception:
                    flash("Cor já cadastrada para este produto.", "erro")
            else:
                flash("Informe o nome da cor.", "erro")

        elif acao == "excluir":
            inv_id = request.form.get("inv_id_excluir")
            if inv_id:
                db.execute("DELETE FROM inventario_estoque WHERE id=? AND produto_id=?", (inv_id, produto_id))
                db.commit()

        return redirect(url_for("inventario_estoque", produto_id=produto_id))

    itens = ordenar_cores(db.execute(
        "SELECT * FROM inventario_estoque WHERE produto_id=?",
        (produto_id,)
    ).fetchall())

    # Labels padrão das colunas (vies='' = coluna oculta; só aparece quando override define label)
    col = {
        'cor':            'Cor/Est',
        'vies':           '',
        'costureira_1':   'Costureira 1',
        'costureira_2':   'Costureira 2',
        'cortado':        'Cortado (X)',
        'est_tecido_pcs': 'Est. Tecido (Pç)',
        'ref_fornecedor': 'REF Fornecedor',
        'fornecedor':     'Fornecedor',
    }
    # Overrides por código de produto
    _col_overrides = {
        '13442': {'cor': 'Estampa', 'ref_fornecedor': 'Tamanho', 'fornecedor': 'Cor Pingente'},
        '12792': {'cor': 'Cores', 'vies': 'Viés', 'costureira_1': 'Costureira', 'est_tecido_pcs': 'Est. Rolo'},
        '12345': {'cor': 'Estampa'},
        '13594': {'cor': 'Estampa', 'vies': 'Viés'},
        '12678': {'costureira_2': 'Fazer Nervura'},
        '13818': {'costureira_2': 'Fazer Nervura'},
    }
    col.update(_col_overrides.get(produto['codigo'], {}))

    return render_template("produto_inventario.html", produto=produto, itens=itens, col=col)


@app.route("/inventario/relatorio")
def inventario_relatorio():
    db = get_db()
    # Apenas produtos que têm ao menos um item no inventário
    produtos = db.execute("""
        SELECT DISTINCT p.id, p.codigo, p.descricao
        FROM produtos p
        JOIN inventario_estoque ie ON ie.produto_id = p.id
        ORDER BY p.descricao COLLATE NOCASE
    """).fetchall()

    _col_defaults = {
        'cor': 'Cor/Est', 'vies': '', 'costureira_1': 'Costureira 1',
        'costureira_2': 'Costureira 2', 'cortado': 'Cortado (X)',
        'est_tecido_pcs': 'Est. Tecido (Pç)', 'ref_fornecedor': 'REF Fornecedor',
        'fornecedor': 'Fornecedor',
    }
    _col_overrides = {
        '13442': {'cor': 'Estampa', 'ref_fornecedor': 'Tamanho', 'fornecedor': 'Cor Pingente'},
        '12792': {'cor': 'Cores', 'vies': 'Viés', 'costureira_1': 'Costureira', 'est_tecido_pcs': 'Est. Rolo'},
        '12345': {'cor': 'Estampa'},
        '13594': {'cor': 'Estampa', 'vies': 'Viés'},
        '12678': {'costureira_2': 'Fazer Nervura'},
        '13818': {'costureira_2': 'Fazer Nervura'},
    }

    relatorio = []
    for p in produtos:
        itens = ordenar_cores(db.execute(
            "SELECT * FROM inventario_estoque WHERE produto_id=?",
            (p["id"],)
        ).fetchall())
        col = dict(_col_defaults)
        col.update(_col_overrides.get(p["codigo"], {}))
        relatorio.append({"produto": p, "itens": itens, "col": col})

    return render_template("inventario_relatorio.html", relatorio=relatorio)


@app.route("/produtos/<int:produto_id>/editar", methods=["GET", "POST"])
def editar_produto(produto_id):
    db = get_db()
    produto = db.execute("SELECT * FROM produtos WHERE id = ?", (produto_id,)).fetchone()
    if produto is None:
        flash("Produto não encontrado.", "erro")
        return redirect(url_for("cadastros_produtos"))
    if request.method == "POST":
        codigo = request.form.get("codigo", "").strip()
        descricao = request.form.get("descricao", "").strip()
        if codigo and descricao:
            try:
                db.execute(
                    "UPDATE produtos SET codigo = ?, descricao = ? WHERE id = ?",
                    (codigo, descricao, produto_id),
                )
                db.commit()
                return redirect(url_for("cadastros_produtos"))
            except sqlite3.IntegrityError:
                flash(f'Já existe um produto cadastrado com o código "{codigo}".', "erro")
    return render_template("produto_editar.html", produto=produto)


@app.route("/produtos/<int:produto_id>/excluir", methods=["POST"])
def excluir_produto(produto_id):
    db = get_db()
    em_uso = db.execute(
        "SELECT COUNT(*) AS n FROM itens_remessa WHERE produto_id = ?", (produto_id,)
    ).fetchone()["n"]
    if em_uso > 0:
        flash("Não é possível excluir: este produto já tem remessas registradas.", "erro")
    else:
        db.execute("DELETE FROM servicos WHERE produto_id = ?", (produto_id,))
        db.execute("DELETE FROM produtos WHERE id = ?", (produto_id,))
        db.commit()
    return redirect(url_for("cadastros_produtos"))


# ---------------------------------------------------------------------------
# Cadastros — Cores/Estampas
# ---------------------------------------------------------------------------

@app.route("/cadastros/cores-estampas")
def cadastros_cores_estampas():
    db = get_db()
    auto_vincular_fotos(db)
    busca = request.args.get("busca", "").strip()
    buscou = "busca" in request.args

    produtos = db.execute("SELECT * FROM produtos ORDER BY descricao").fetchall()
    catalogo_cores = db.execute(
        "SELECT * FROM catalogo_cores ORDER BY descricao COLLATE NOCASE"
    ).fetchall()

    if busca:
        like = f"%{busca}%"
        cores_estampas = db.execute(
            """SELECT cores_estampas.*, produtos.descricao AS produto_descricao
               FROM cores_estampas JOIN produtos ON produtos.id = cores_estampas.produto_id
               WHERE produtos.descricao LIKE ? OR produtos.codigo LIKE ? OR cores_estampas.descricao LIKE ?
               ORDER BY CAST(SUBSTR(cores_estampas.codigo, 3) AS INTEGER), cores_estampas.descricao COLLATE NOCASE""",
            (like, like, like)
        ).fetchall()
    else:
        cores_estampas = db.execute(
            """SELECT cores_estampas.*, produtos.descricao AS produto_descricao
               FROM cores_estampas JOIN produtos ON produtos.id = cores_estampas.produto_id
               ORDER BY CAST(SUBSTR(cores_estampas.codigo, 3) AS INTEGER), cores_estampas.descricao COLLATE NOCASE"""
        ).fetchall()

    return render_template("cadastro_cores_estampas.html", produtos=produtos,
                           cores_estampas=cores_estampas, catalogo_cores=catalogo_cores,
                           busca=busca)


@app.route("/catalogo-cores/adicionar", methods=["POST"])
def add_catalogo_cor():
    descricao = request.form.get("nova_cor", "").strip().upper()
    if descricao:
        db = get_db()
        try:
            db.execute("INSERT INTO catalogo_cores (descricao) VALUES (?)", (descricao,))
            db.commit()
        except sqlite3.IntegrityError:
            flash(f'Cor/Estampa "{descricao}" já existe no catálogo.', "erro")
    return redirect(url_for("cadastros_cores_estampas"))


@app.route("/catalogo-cores/<int:cor_id>/editar", methods=["POST"])
def editar_catalogo_cor(cor_id):
    db = get_db()
    nova_descricao = request.form.get("descricao", "").strip().upper()
    if not nova_descricao:
        flash("Descrição não pode ser vazia.", "erro")
        return redirect(url_for("cadastros_cores_estampas"))
    cat = db.execute("SELECT descricao FROM catalogo_cores WHERE id = ?", (cor_id,)).fetchone()
    if not cat:
        flash("Cor/estampa não encontrada.", "erro")
        return redirect(url_for("cadastros_cores_estampas"))
    descricao_antiga = cat["descricao"]
    try:
        db.execute("UPDATE catalogo_cores SET descricao = ? WHERE id = ?", (nova_descricao, cor_id))
        # Sincroniza automaticamente todas as atribuições que usavam a descrição antiga
        db.execute(
            "UPDATE cores_estampas SET descricao = ? WHERE descricao = ?",
            (nova_descricao, descricao_antiga),
        )
        db.commit()
    except sqlite3.IntegrityError:
        flash(f'Já existe uma cor/estampa com o nome "{nova_descricao}" no catálogo.', "erro")
    return redirect(url_for("cadastros_cores_estampas"))


@app.route("/catalogo-cores/<int:cor_id>/excluir", methods=["POST"])
def excluir_catalogo_cor(cor_id):
    db = get_db()
    em_uso = db.execute(
        "SELECT COUNT(*) AS n FROM cores_estampas WHERE descricao = (SELECT descricao FROM catalogo_cores WHERE id = ?)",
        (cor_id,)
    ).fetchone()["n"]
    if em_uso > 0:
        flash("Não é possível excluir: esta cor/estampa já está atribuída a um produto.", "erro")
    else:
        db.execute("DELETE FROM catalogo_cores WHERE id = ?", (cor_id,))
        db.commit()
    return redirect(url_for("cadastros_cores_estampas"))


@app.route("/cadastros/cor-estampa", methods=["POST"])
def add_cor_estampa():
    produto_id = request.form.get("produto_id")
    catalogo_cor_id = request.form.get("catalogo_cor_id")
    if produto_id and catalogo_cor_id:
        db = get_db()
        cat = db.execute("SELECT descricao FROM catalogo_cores WHERE id = ?", (catalogo_cor_id,)).fetchone()
        if not cat:
            flash("Cor/estampa não encontrada no catálogo.", "erro")
            return redirect(url_for("cadastros_cores_estampas"))
        descricao = cat["descricao"]
        ja_existe = db.execute(
            "SELECT id FROM cores_estampas WHERE produto_id = ? AND descricao = ?",
            (produto_id, descricao),
        ).fetchone()
        if ja_existe:
            flash(f"A cor/estampa '{descricao}' já está atribuída a este produto.", "erro")
        else:
            codigo = proximo_codigo(db, "cores_estampas", "CE")
            db.execute(
                "INSERT INTO cores_estampas (codigo, produto_id, descricao) VALUES (?, ?, ?)",
                (codigo, produto_id, descricao),
            )
            db.commit()
    return redirect(url_for("cadastros_cores_estampas"))


def auto_vincular_fotos(db):
    """Escaneia static/fotos_estampas/ e vincula arquivos cujo nome bate com cores_estampas.codigo."""
    for arquivo in FOTOS_DIR.iterdir():
        if arquivo.suffix.lower() in EXTENSOES_FOTO:
            codigo = arquivo.stem.upper()
            db.execute(
                "UPDATE cores_estampas SET foto = ? WHERE UPPER(codigo) = ?",
                (arquivo.name, codigo),
            )
    db.commit()


@app.route("/cores-estampas/<int:cor_id>/foto", methods=["POST"])
def upload_foto_estampa(cor_id):
    db = get_db()
    ce = db.execute("SELECT codigo FROM cores_estampas WHERE id = ?", (cor_id,)).fetchone()
    if ce is None:
        flash("Atribuição não encontrada.", "erro")
        return redirect(url_for("cadastros_cores_estampas"))
    arquivo = request.files.get("foto")
    if not arquivo or arquivo.filename == "":
        flash("Selecione um arquivo de imagem.", "erro")
        return redirect(url_for("cadastros_cores_estampas"))
    ext = Path(arquivo.filename).suffix.lower()
    if ext not in EXTENSOES_FOTO:
        flash("Formato não suportado. Use JPG, PNG ou WEBP.", "erro")
        return redirect(url_for("cadastros_cores_estampas"))
    nome_arquivo = ce["codigo"].upper() + ext
    arquivo.save(FOTOS_DIR / nome_arquivo)
    db.execute("UPDATE cores_estampas SET foto = ? WHERE id = ?", (nome_arquivo, cor_id))
    db.commit()
    flash("Foto vinculada com sucesso.", "ok")
    return redirect(url_for("cadastros_cores_estampas"))


@app.route("/cores-estampas/<int:cor_id>/foto/remover", methods=["POST"])
def remover_foto_estampa(cor_id):
    db = get_db()
    ce = db.execute("SELECT foto FROM cores_estampas WHERE id = ?", (cor_id,)).fetchone()
    if ce and ce["foto"]:
        caminho = FOTOS_DIR / ce["foto"]
        if caminho.exists():
            caminho.unlink()
        db.execute("UPDATE cores_estampas SET foto = NULL WHERE id = ?", (cor_id,))
        db.commit()
        flash("Foto removida.", "ok")
    return redirect(url_for("cadastros_cores_estampas"))


@app.route("/cores-estampas/<int:cor_id>")
def ver_cor_estampa(cor_id):
    db = get_db()
    cor = db.execute(
        """SELECT cores_estampas.*, produtos.descricao AS produto_descricao
           FROM cores_estampas JOIN produtos ON produtos.id = cores_estampas.produto_id WHERE cores_estampas.id = ?""",
        (cor_id,),
    ).fetchone()
    if cor is None:
        flash("Cor/Estampa não encontrada.", "erro")
        return redirect(url_for("cadastros_cores_estampas"))
    return render_template("cor_estampa_ver.html", cor=cor)


@app.route("/cores-estampas/<int:cor_id>/editar", methods=["GET", "POST"])
def editar_cor_estampa(cor_id):
    db = get_db()
    cor = db.execute("SELECT * FROM cores_estampas WHERE id = ?", (cor_id,)).fetchone()
    if cor is None:
        flash("Cor/Estampa não encontrada.", "erro")
        return redirect(url_for("cadastros_cores_estampas"))
    if request.method == "POST":
        descricao = request.form.get("descricao", "").strip()
        if descricao:
            db.execute("UPDATE cores_estampas SET descricao = ? WHERE id = ?", (descricao, cor_id))
            db.commit()
            return redirect(url_for("cadastros_cores_estampas"))
    return render_template("cor_estampa_editar.html", cor=cor)


@app.route("/cores-estampas/<int:cor_id>/excluir", methods=["POST"])
def excluir_cor_estampa(cor_id):
    db = get_db()
    em_uso = db.execute(
        "SELECT COUNT(*) AS n FROM itens_remessa WHERE cor_estampa_id = ?", (cor_id,)
    ).fetchone()["n"]
    if em_uso > 0:
        flash("Não é possível excluir: esta cor/estampa já tem remessas registradas.", "erro")
    else:
        db.execute("DELETE FROM cores_estampas WHERE id = ?", (cor_id,))
        db.commit()
    return redirect(url_for("cadastros_cores_estampas"))


# ---------------------------------------------------------------------------
# Cadastros — Serviços
# ---------------------------------------------------------------------------

@app.route("/cadastros/servicos")
def cadastros_servicos():
    db = get_db()
    produtos = db.execute("SELECT * FROM produtos ORDER BY descricao").fetchall()
    catalogo_servicos = db.execute(
        "SELECT * FROM catalogo_servicos ORDER BY descricao COLLATE NOCASE"
    ).fetchall()
    servicos = db.execute(
        """SELECT servicos.*, produtos.codigo AS produto_codigo, produtos.descricao AS produto_descricao
           FROM servicos JOIN produtos ON produtos.id = servicos.produto_id
           ORDER BY produtos.descricao, servicos.descricao COLLATE NOCASE"""
    ).fetchall()
    return render_template("cadastro_servicos.html", produtos=produtos, servicos=servicos,
                           catalogo_servicos=catalogo_servicos)


@app.route("/catalogo-servicos/adicionar", methods=["POST"])
def add_catalogo_servico():
    descricao = request.form.get("novo_servico", "").strip().upper()
    if descricao:
        db = get_db()
        try:
            db.execute("INSERT INTO catalogo_servicos (descricao) VALUES (?)", (descricao,))
            db.commit()
        except sqlite3.IntegrityError:
            flash(f'"{descricao}" já existe no catálogo.', "erro")
    return redirect(url_for("cadastros_servicos"))


@app.route("/catalogo-servicos/<int:servico_id>/editar", methods=["POST"])
def editar_catalogo_servico(servico_id):
    db = get_db()
    nova_descricao = request.form.get("descricao", "").strip().upper()
    if not nova_descricao:
        flash("Descrição não pode ser vazia.", "erro")
        return redirect(url_for("cadastros_servicos"))
    cat = db.execute("SELECT descricao FROM catalogo_servicos WHERE id = ?", (servico_id,)).fetchone()
    if not cat:
        flash("Serviço não encontrado.", "erro")
        return redirect(url_for("cadastros_servicos"))
    descricao_antiga = cat["descricao"]
    try:
        db.execute("UPDATE catalogo_servicos SET descricao = ? WHERE id = ?", (nova_descricao, servico_id))
        # Sincroniza automaticamente todas as atribuições que usavam a descrição antiga
        db.execute(
            "UPDATE servicos SET descricao = ? WHERE descricao = ?",
            (nova_descricao, descricao_antiga),
        )
        db.commit()
    except sqlite3.IntegrityError:
        flash(f"Já existe um serviço com o nome '{nova_descricao}' no catálogo.", "erro")
    return redirect(url_for("cadastros_servicos"))


@app.route("/catalogo-servicos/<int:servico_id>/excluir", methods=["POST"])
def excluir_catalogo_servico(servico_id):
    db = get_db()
    db.execute("DELETE FROM catalogo_servicos WHERE id = ?", (servico_id,))
    db.commit()
    return redirect(url_for("cadastros_servicos"))


@app.route("/cadastros/servico", methods=["POST"])
def add_servico():
    produto_id = request.form.get("produto_id")
    descricao = request.form.get("descricao", "").strip().upper()
    valor_com = request.form.get("valor_com_registro", "0").strip()
    valor_sem = request.form.get("valor_sem_registro", "0").strip()
    if not produto_id or not descricao:
        flash("Produto e serviço são obrigatórios.", "erro")
        return redirect(url_for("cadastros_servicos"))
    try:
        v_com = float(valor_com or 0)
        v_sem = float(valor_sem or 0)
    except ValueError:
        v_com = v_sem = 0
    if v_com <= 0 or v_sem <= 0:
        flash("Os valores com e sem registro devem ser maiores que zero.", "erro")
        return redirect(url_for("cadastros_servicos"))
    db = get_db()
    existente = db.execute(
        "SELECT id FROM servicos WHERE produto_id = ? AND descricao = ?", (produto_id, descricao)
    ).fetchone()
    if existente:
        flash(f'O serviço "{descricao}" já está atribuído a este produto. Para alterar o valor, use VISUALIZAR → EDITAR.', "erro")
        return redirect(url_for("cadastros_servicos"))
    codigo = proximo_codigo(db, "servicos", "SV")
    db.execute(
        "INSERT INTO servicos (codigo, produto_id, descricao, valor_com_registro, valor_sem_registro) VALUES (?, ?, ?, ?, ?)",
        (codigo, produto_id, descricao, v_com, v_sem),
    )
    db.commit()
    return redirect(url_for("cadastros_servicos"))


@app.route("/servicos/<int:servico_id>")
def ver_servico(servico_id):
    db = get_db()
    servico = db.execute(
        """SELECT servicos.*, produtos.codigo AS produto_codigo, produtos.descricao AS produto_descricao
           FROM servicos JOIN produtos ON produtos.id = servicos.produto_id WHERE servicos.id = ?""",
        (servico_id,),
    ).fetchone()
    if servico is None:
        flash("Serviço não encontrado.", "erro")
        return redirect(url_for("cadastros_servicos"))
    return render_template("servico_ver.html", servico=servico)


@app.route("/servicos/<int:servico_id>/editar", methods=["GET", "POST"])
def editar_servico(servico_id):
    db = get_db()
    servico = db.execute("SELECT * FROM servicos WHERE id = ?", (servico_id,)).fetchone()
    if servico is None:
        flash("Serviço não encontrado.", "erro")
        return redirect(url_for("cadastros_servicos"))
    if request.method == "POST":
        valor_com = request.form.get("valor_com_registro", "0").strip()
        valor_sem = request.form.get("valor_sem_registro", "0").strip()
        try:
            v_com = float(valor_com or 0)
            v_sem = float(valor_sem or 0)
        except ValueError:
            v_com = v_sem = 0
        if v_com <= 0 or v_sem <= 0:
            flash("Os valores com e sem registro devem ser maiores que zero.", "erro")
            return redirect(url_for("editar_servico", servico_id=servico_id))
        db.execute(
            "UPDATE servicos SET valor_com_registro = ?, valor_sem_registro = ? WHERE id = ?",
            (v_com, v_sem, servico_id),
        )
        db.commit()
        return redirect(url_for("cadastros_servicos"))
    produtos = db.execute("SELECT * FROM produtos ORDER BY descricao").fetchall()
    return render_template("servico_editar.html", servico=servico, produtos=produtos)


@app.route("/servicos/<int:servico_id>/excluir", methods=["POST"])
def excluir_servico(servico_id):
    db = get_db()
    em_uso = db.execute(
        "SELECT COUNT(*) AS n FROM item_servicos_remessa WHERE servico_id = ?", (servico_id,)
    ).fetchone()["n"]
    if em_uso > 0:
        flash("Não é possível excluir: este serviço já tem remessas registradas.", "erro")
    else:
        db.execute("DELETE FROM servicos WHERE id = ?", (servico_id,))
        db.commit()
    return redirect(url_for("cadastros_servicos"))


# ---------------------------------------------------------------------------
# Remessas
# ---------------------------------------------------------------------------

def itens_da_remessa(db, remessa_id):
    itens = db.execute(
        """SELECT itens_remessa.*,
                  produtos.codigo AS produto_codigo, produtos.descricao AS produto_descricao,
                  cores_estampas.codigo AS cor_codigo, cores_estampas.descricao AS cor_descricao,
                  cores_estampas.foto AS cor_foto,
                  terceirizados.registrado AS terceirizado_registrado
           FROM itens_remessa
           JOIN produtos ON produtos.id = itens_remessa.produto_id
           JOIN cores_estampas ON cores_estampas.id = itens_remessa.cor_estampa_id
           JOIN remessas ON remessas.id = itens_remessa.remessa_id
           JOIN terceirizados ON terceirizados.id = remessas.terceirizado_id
           WHERE itens_remessa.remessa_id = ?
           ORDER BY (itens_remessa.prioridade IS NULL), itens_remessa.prioridade, itens_remessa.id""",
        (remessa_id,),
    ).fetchall()
    itens_view = []
    for item in itens:
        retornado = qtd_retornada(db, item["id"])
        registrado = item["terceirizado_registrado"]
        svcs = db.execute(
            """SELECT isr.id AS isr_id, isr.servico_id,
                      s.descricao AS servico_descricao,
                      s.valor_com_registro, s.valor_sem_registro
               FROM item_servicos_remessa isr
               JOIN servicos s ON s.id = isr.servico_id
               WHERE isr.item_remessa_id = ?
               ORDER BY s.descricao""",
            (item["id"],),
        ).fetchall()
        svcs_view = []
        subtotal = 0
        for svc in svcs:
            valor = svc["valor_com_registro"] if registrado else svc["valor_sem_registro"]
            sub = item["qtd_enviada"] * valor
            subtotal += sub
            svcs_view.append({**dict(svc), "servico_valor": valor, "subtotal_servico": sub})
        servico_descricao_concat = ", ".join(s["servico_descricao"] for s in svcs_view) if svcs_view else "—"
        itens_view.append({
            **dict(item),
            "produto_completo": f"{item['produto_codigo']}-{item['cor_descricao']}",
            "qtd_retornada": retornado,
            "pendente": item["qtd_enviada"] - retornado,
            "servicos": svcs_view,
            "subtotal": subtotal,
            "servico_descricao": servico_descricao_concat,
            "servico_valor": subtotal / item["qtd_enviada"] if item["qtd_enviada"] else 0,
        })
    return itens_view


@app.route("/remessas")
def remessas():
    db = get_db()
    terceirizados = db.execute("SELECT * FROM terceirizados ORDER BY nome").fetchall()
    produtos = db.execute("SELECT * FROM produtos ORDER BY descricao").fetchall()
    cores_estampas = db.execute("SELECT * FROM cores_estampas ORDER BY descricao").fetchall()
    servicos = db.execute("SELECT * FROM servicos ORDER BY descricao").fetchall()

    filtro_terceirizado_id = request.args.get("filtro_terceirizado_id", "").strip()
    filtro_data_inicio = request.args.get("filtro_data_inicio", "").strip()
    filtro_data_fim = request.args.get("filtro_data_fim", "").strip()
    filtro_numero = request.args.get("filtro_numero", "").strip()
    filtro_produto = request.args.get("filtro_produto", "").strip()
    filtro_status = request.args.getlist("filtro_status")
    buscou = bool(request.args)

    remessas_view = []
    if buscou:
        query = """SELECT remessas.*, terceirizados.nome AS terceirizado_nome
                   FROM remessas JOIN terceirizados ON terceirizados.id = remessas.terceirizado_id
                   WHERE 1=1"""
        params = []
        if filtro_terceirizado_id:
            query += " AND remessas.terceirizado_id = ?"
            params.append(filtro_terceirizado_id)
        if filtro_data_inicio:
            query += " AND remessas.data_envio >= ?"
            params.append(filtro_data_inicio)
        if filtro_data_fim:
            query += " AND remessas.data_envio <= ?"
            params.append(filtro_data_fim)
        if filtro_numero:
            query += " AND remessas.numero = ?"
            params.append(filtro_numero)
        if filtro_produto:
            termo = f"%{filtro_produto}%"
            query += """ AND remessas.id IN (
                SELECT ir.remessa_id FROM itens_remessa ir
                JOIN produtos p ON p.id = ir.produto_id
                WHERE p.codigo LIKE ? OR p.descricao LIKE ?)"""
            params.extend([termo, termo])
        query += " ORDER BY remessas.numero DESC"

        cabecalhos = db.execute(query, params).fetchall()
        hoje = date.today()
        for r in cabecalhos:
            itens = itens_da_remessa(db, r["id"])
            tem_pendente = any(i["pendente"] > 0 for i in itens)
            try:
                data_envio = date.fromisoformat(r["data_envio"])
                dias = (hoje - data_envio).days if tem_pendente else 0
            except (ValueError, TypeError):
                dias = 0
            total_env = sum(i["qtd_enviada"] for i in itens)
            total_ret = sum(i["qtd_retornada"] for i in itens)
            pct = round(total_ret * 100 / total_env) if total_env else 0
            pago = remessa_paga(db, r["id"])
            if total_ret == 0:
                status_remessa = "pendente"
            elif total_ret >= total_env:
                status_remessa = "concluido"
            else:
                status_remessa = "parcial"
            if filtro_status and status_remessa not in filtro_status:
                continue
            remessas_view.append({
                **dict(r),
                "itens": itens,
                "pago": pago,
                "tem_pagamento_parcial": (not pago) and remessa_tem_retorno_pago(db, r["id"]),
                "dias_pendente": dias,
                "pct_retornado": pct,
                "total_enviado": total_env,
                "total_retornado": total_ret,
            })

    return render_template(
        "remessas.html",
        terceirizados=terceirizados,
        produtos=produtos,
        cores_estampas=cores_estampas,
        servicos=servicos,
        remessas=remessas_view,
        buscou=buscou,
        proximo_numero=proximo_numero(db, "remessas"),
        hoje=date.today().isoformat(),
        filtro_terceirizado_id=filtro_terceirizado_id,
        filtro_data_inicio=filtro_data_inicio,
        filtro_data_fim=filtro_data_fim,
        filtro_numero=filtro_numero,
        filtro_produto=filtro_produto,
        filtro_status=filtro_status,
    )


@app.route("/remessas/nova", methods=["POST"])
def nova_remessa():
    db = get_db()
    produto_ids       = request.form.getlist("produto_id")
    cor_ids           = request.form.getlist("cor_estampa_id")
    quantidades       = request.form.getlist("qtd_enviada")
    prioridades       = request.form.getlist("prioridade")
    previsoes_entrega = request.form.getlist("previsao_entrega")

    itens_validos = []
    for idx, (produto_id, cor_id, qtd, prioridade) in enumerate(
            zip(produto_ids, cor_ids, quantidades, prioridades)):
        if not produto_id or not cor_id or not qtd:
            continue
        try:
            qtd_int = int(qtd)
        except ValueError:
            continue
        if qtd_int <= 0:
            continue
        svc_ids = [s for s in request.form.getlist(f"svc_id_{idx}") if s]
        if not svc_ids:
            continue
        previsao = previsoes_entrega[idx].strip() if idx < len(previsoes_entrega) else ""
        itens_validos.append((produto_id, cor_id, qtd_int,
                               int(prioridade) if prioridade else None, svc_ids,
                               previsao or None))

    if not itens_validos:
        flash("Informe ao menos um item com quantidade e pelo menos um serviço.", "erro")
        return redirect(url_for("remessas"))

    terceirizado_id = request.form.get("terceirizado_id", "").strip()
    data_envio      = request.form.get("data_envio", "").strip()
    if not terceirizado_id or not data_envio:
        flash("Informe o prestador de serviço e a data de envio.", "erro")
        return redirect(url_for("remessas"))

    numero     = proximo_numero(db, "remessas")
    observacao = request.form.get("observacao", "").strip()
    try:
        cur = db.execute(
            "INSERT INTO remessas (numero, terceirizado_id, data_envio, observacao, usuario_nome) VALUES (?, ?, ?, ?, ?)",
            (numero, terceirizado_id, data_envio, observacao, session.get("usuario_nome", "")),
        )
    except Exception:
        flash("Erro ao registrar a remessa. Tente novamente.", "erro")
        return redirect(url_for("remessas"))
    remessa_id = cur.lastrowid

    for produto_id, cor_id, qtd_int, prioridade, svc_ids, previsao in itens_validos:
        cur2 = db.execute(
            """INSERT INTO itens_remessa
               (remessa_id, produto_id, cor_estampa_id, qtd_enviada, prioridade, previsao_entrega)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (remessa_id, produto_id, cor_id, qtd_int, prioridade, previsao),
        )
        item_id = cur2.lastrowid
        for svc_id in svc_ids:
            db.execute(
                "INSERT OR IGNORE INTO item_servicos_remessa (item_remessa_id, servico_id) VALUES (?, ?)",
                (item_id, svc_id),
            )

    registrar_historico(db, "remessas", remessa_id, f"Remessa Nº {numero} criada com {len(itens_validos)} item(ns)")
    db.commit()
    return redirect(url_for("confirmacao_remessa", remessa_id=remessa_id))


@app.route("/remessas/<int:remessa_id>/confirmacao")
def confirmacao_remessa(remessa_id):
    db = get_db()
    remessa = db.execute(
        """SELECT remessas.*, terceirizados.nome AS terceirizado_nome
           FROM remessas JOIN terceirizados ON terceirizados.id = remessas.terceirizado_id
           WHERE remessas.id = ?""",
        (remessa_id,),
    ).fetchone()
    if remessa is None:
        flash("Remessa não encontrada.", "erro")
        return redirect(url_for("remessas"))
    return render_template("remessa_confirmacao.html", remessa=remessa)


@app.route("/remessas/<int:remessa_id>/editar")
def editar_remessa(remessa_id):
    db = get_db()
    remessa = db.execute(
        """SELECT remessas.*, terceirizados.nome AS terceirizado_nome, terceirizados.registrado AS terceirizado_registrado
           FROM remessas JOIN terceirizados ON terceirizados.id = remessas.terceirizado_id
           WHERE remessas.id = ?""",
        (remessa_id,)
    ).fetchone()
    if remessa is None:
        flash("Remessa não encontrada.", "erro")
        return redirect(url_for("remessas"))

    itens_editando = []
    for item in itens_da_remessa(db, remessa_id):
        itens_editando.append({
            "id": item["id"],
            "produto_id": item["produto_id"],
            "cor_estampa_id": item["cor_estampa_id"],
            "qtd_enviada": item["qtd_enviada"],
            "qtd_retornada": item["qtd_retornada"],
            "prioridade": item["prioridade"] or "",
            "previsao_entrega": item["previsao_entrega"] or "",
            "servico_ids": [s["servico_id"] for s in item["servicos"]],
        })

    terceirizados = db.execute("SELECT * FROM terceirizados ORDER BY nome").fetchall()
    produtos = db.execute("SELECT * FROM produtos ORDER BY descricao").fetchall()
    cores_estampas = db.execute("SELECT * FROM cores_estampas ORDER BY descricao").fetchall()
    servicos = db.execute("SELECT * FROM servicos ORDER BY descricao").fetchall()

    return render_template(
        "remessas.html",
        remessa_editando=remessa,
        itens_editando=itens_editando,
        terceirizados=terceirizados,
        produtos=produtos,
        cores_estampas=cores_estampas,
        servicos=servicos,
        proximo_numero=remessa["numero"],
        hoje=remessa["data_envio"],
        remessas=[],
        buscou=False,
        filtro_terceirizado_id="",
        filtro_data_inicio="",
        filtro_data_fim="",
    )


@app.route("/remessas/<int:remessa_id>/salvar", methods=["POST"])
def salvar_remessa(remessa_id):
    db = get_db()
    remessa = db.execute("SELECT * FROM remessas WHERE id = ?", (remessa_id,)).fetchone()
    if remessa is None:
        flash("Remessa não encontrada.", "erro")
        return redirect(url_for("remessas"))

    produto_ids = request.form.getlist("produto_id")
    cor_ids = request.form.getlist("cor_estampa_id")
    quantidades = request.form.getlist("qtd_enviada")
    prioridades = request.form.getlist("prioridade")
    previsoes_entrega = request.form.getlist("previsao_entrega")

    itens_validos = []
    for idx, (produto_id, cor_id, qtd, prioridade) in enumerate(
            zip(produto_ids, cor_ids, quantidades, prioridades)):
        if not produto_id or not cor_id or not qtd:
            continue
        try:
            qtd_int = int(qtd)
        except ValueError:
            continue
        if qtd_int <= 0:
            continue
        svc_ids = [s for s in request.form.getlist(f"svc_id_{idx}") if s]
        if not svc_ids:
            continue
        previsao = previsoes_entrega[idx].strip() if idx < len(previsoes_entrega) else ""
        existing_id_raw = request.form.get(f"existing_item_id_{idx}", "").strip()
        itens_validos.append({
            "produto_id": produto_id, "cor_id": cor_id, "qtd": qtd_int,
            "prioridade": int(prioridade) if prioridade else None,
            "svc_ids": svc_ids, "previsao": previsao or None,
            "existing_item_id": int(existing_id_raw) if existing_id_raw else None,
        })

    data_envio = request.form.get("data_envio", "").strip()
    observacao = request.form.get("observacao", "").strip()
    terceirizado_id = request.form.get("terceirizado_id", "").strip() or remessa["terceirizado_id"]

    db.execute(
        "UPDATE remessas SET data_envio = ?, observacao = ?, terceirizado_id = ? WHERE id = ?",
        (data_envio, observacao, terceirizado_id, remessa_id)
    )

    keep_ids = set()
    for item in itens_validos:
        if item["existing_item_id"]:
            eid = item["existing_item_id"]
            keep_ids.add(eid)
            db.execute(
                "UPDATE itens_remessa SET qtd_enviada=?, prioridade=?, previsao_entrega=? WHERE id=? AND remessa_id=?",
                (item["qtd"], item["prioridade"], item["previsao"], eid, remessa_id)
            )
            db.execute("DELETE FROM item_servicos_remessa WHERE item_remessa_id=?", (eid,))
            for svc_id in item["svc_ids"]:
                db.execute(
                    "INSERT OR IGNORE INTO item_servicos_remessa (item_remessa_id, servico_id) VALUES (?,?)",
                    (eid, svc_id)
                )
        else:
            cur = db.execute(
                "INSERT INTO itens_remessa (remessa_id, produto_id, cor_estampa_id, qtd_enviada, prioridade, previsao_entrega) VALUES (?,?,?,?,?,?)",
                (remessa_id, item["produto_id"], item["cor_id"], item["qtd"], item["prioridade"], item["previsao"])
            )
            new_id = cur.lastrowid
            keep_ids.add(new_id)
            for svc_id in item["svc_ids"]:
                db.execute(
                    "INSERT OR IGNORE INTO item_servicos_remessa (item_remessa_id, servico_id) VALUES (?,?)",
                    (new_id, svc_id)
                )

    for row in db.execute("SELECT id FROM itens_remessa WHERE remessa_id=?", (remessa_id,)).fetchall():
        if row["id"] not in keep_ids and qtd_retornada(db, row["id"]) == 0:
            db.execute("DELETE FROM item_servicos_remessa WHERE item_remessa_id=?", (row["id"],))
            db.execute("DELETE FROM itens_remessa WHERE id=?", (row["id"],))

    registrar_historico(db, "remessas", remessa_id, f"Remessa Nº {remessa['numero']} editada")
    db.commit()
    remessa_conf = db.execute(
        """SELECT remessas.*, terceirizados.nome AS terceirizado_nome
           FROM remessas JOIN terceirizados ON terceirizados.id = remessas.terceirizado_id
           WHERE remessas.id = ?""", (remessa_id,)
    ).fetchone()
    return render_template("remessa_confirmacao.html", remessa=remessa_conf, acao="atualizada")


@app.route("/remessas/<int:remessa_id>/atualizar-observacao", methods=["POST"])
def atualizar_observacao_remessa(remessa_id):
    db = get_db()
    observacao = request.form.get("observacao", "").strip()
    db.execute("UPDATE remessas SET observacao = ? WHERE id = ?", (observacao, remessa_id))
    db.commit()
    flash("Observação atualizada.", "sucesso")
    return redirect(url_for("editar_remessa", remessa_id=remessa_id))


@app.route("/remessas/<int:remessa_id>/adicionar-item", methods=["POST"])
def adicionar_item_remessa(remessa_id):
    db = get_db()
    remessa = db.execute("SELECT * FROM remessas WHERE id = ?", (remessa_id,)).fetchone()
    if remessa is None:
        flash("Remessa não encontrada.", "erro")
        return redirect(url_for("remessas"))
    produto_id = request.form.get("produto_id")
    cor_id     = request.form.get("cor_estampa_id")
    qtd        = request.form.get("qtd_enviada", "0")
    prioridade = request.form.get("prioridade", "").strip()
    svc_ids    = [s for s in request.form.getlist("servico_id") if s]
    if not produto_id or not cor_id or not qtd or not svc_ids:
        flash("Preencha produto, cor, quantidade e ao menos um serviço.", "erro")
        return redirect(url_for("editar_remessa", remessa_id=remessa_id))
    try:
        qtd_int = int(qtd)
        if qtd_int <= 0:
            raise ValueError
    except ValueError:
        flash("Quantidade inválida.", "erro")
        return redirect(url_for("editar_remessa", remessa_id=remessa_id))
    cur = db.execute(
        """INSERT INTO itens_remessa
           (remessa_id, produto_id, cor_estampa_id, qtd_enviada, prioridade)
           VALUES (?, ?, ?, ?, ?)""",
        (remessa_id, produto_id, cor_id, qtd_int,
         int(prioridade) if prioridade else None),
    )
    item_id = cur.lastrowid
    for svc_id in svc_ids:
        db.execute(
            "INSERT OR IGNORE INTO item_servicos_remessa (item_remessa_id, servico_id) VALUES (?, ?)",
            (item_id, svc_id),
        )
    db.commit()
    return redirect(url_for("editar_remessa", remessa_id=remessa_id))


@app.route("/itens-remessa/<int:item_id>/servicos/adicionar", methods=["POST"])
def adicionar_servico_item(item_id):
    db = get_db()
    item = db.execute("SELECT * FROM itens_remessa WHERE id = ?", (item_id,)).fetchone()
    if item is None:
        flash("Item não encontrado.", "erro")
        return redirect(url_for("remessas"))
    if item_tem_retorno_pago(db, item_id):
        flash("Item com pagamento confirmado não pode ser alterado.", "erro")
        return redirect(url_for("editar_remessa", remessa_id=item["remessa_id"]))
    servico_id = request.form.get("servico_id")
    if not servico_id:
        flash("Selecione um serviço.", "erro")
        return redirect(url_for("editar_remessa", remessa_id=item["remessa_id"]))
    db.execute(
        "INSERT OR IGNORE INTO item_servicos_remessa (item_remessa_id, servico_id) VALUES (?, ?)",
        (item_id, servico_id),
    )
    db.commit()
    return redirect(url_for("editar_remessa", remessa_id=item["remessa_id"]))


@app.route("/item-servico/<int:isr_id>/excluir", methods=["POST"])
def excluir_servico_item(isr_id):
    db = get_db()
    isr = db.execute(
        """SELECT isr.*, ir.remessa_id, ir.id AS item_id
           FROM item_servicos_remessa isr
           JOIN itens_remessa ir ON ir.id = isr.item_remessa_id
           WHERE isr.id = ?""",
        (isr_id,),
    ).fetchone()
    if isr is None:
        flash("Serviço não encontrado.", "erro")
        return redirect(url_for("remessas"))
    remessa_id = isr["remessa_id"]
    item_id    = isr["item_id"]
    if item_tem_retorno_pago(db, item_id):
        flash("Item com pagamento confirmado não pode ser alterado.", "erro")
        return redirect(url_for("editar_remessa", remessa_id=remessa_id))
    count = db.execute(
        "SELECT COUNT(*) AS n FROM item_servicos_remessa WHERE item_remessa_id = ?",
        (item_id,),
    ).fetchone()["n"]
    if count <= 1:
        flash("O item precisa ter ao menos um serviço.", "erro")
        return redirect(url_for("editar_remessa", remessa_id=remessa_id))
    db.execute("DELETE FROM item_servicos_remessa WHERE id = ?", (isr_id,))
    db.commit()
    return redirect(url_for("editar_remessa", remessa_id=remessa_id))


@app.route("/remessas/<int:remessa_id>/excluir", methods=["POST"])
def excluir_remessa(remessa_id):
    if not tem_permissao("alterar_excluir_remessa"):
        flash("Você não tem permissão para excluir remessas.", "erro")
        return redirect(url_for("remessas"))
    db = get_db()
    em_uso = db.execute(
        """SELECT COUNT(*) AS n FROM itens_retorno
           JOIN itens_remessa ON itens_remessa.id = itens_retorno.item_remessa_id
           WHERE itens_remessa.remessa_id = ?""",
        (remessa_id,),
    ).fetchone()["n"]
    if em_uso > 0:
        flash("Não é possível excluir: esta remessa já tem retornos vinculados.", "erro")
    elif remessa_tem_retorno_pago(db, remessa_id):
        flash("Esta remessa não pode mais ser excluída: o pagamento do período já foi confirmado.", "erro")
    else:
        remessa = db.execute("SELECT numero FROM remessas WHERE id = ?", (remessa_id,)).fetchone()
        item_ids = [r["id"] for r in db.execute(
            "SELECT id FROM itens_remessa WHERE remessa_id = ?", (remessa_id,)).fetchall()]
        for iid in item_ids:
            db.execute("DELETE FROM item_servicos_remessa WHERE item_remessa_id = ?", (iid,))
        db.execute("DELETE FROM itens_remessa WHERE remessa_id = ?", (remessa_id,))
        db.execute("DELETE FROM remessas WHERE id = ?", (remessa_id,))
        if remessa:
            registrar_historico(db, "remessas", remessa_id, f"Remessa Nº {remessa['numero']} excluída")
        db.commit()
    return redirect(url_for("remessas"))


@app.route("/remessas/exportar-excel")
def exportar_remessas_excel():
    import io, openpyxl
    from openpyxl.styles import Font, PatternFill, Alignment

    db = get_db()
    filtro_terc = request.args.get("filtro_terceirizado_id", "").strip()
    filtro_ini  = request.args.get("filtro_data_inicio", "").strip()
    filtro_fim  = request.args.get("filtro_data_fim", "").strip()

    query = """
        SELECT remessas.*, terceirizados.nome AS terceirizado_nome, terceirizados.codigo AS terceirizado_codigo
        FROM remessas JOIN terceirizados ON terceirizados.id = remessas.terceirizado_id
        WHERE 1=1
    """
    params = []
    if filtro_terc:
        query += " AND remessas.terceirizado_id = ?"; params.append(filtro_terc)
    if filtro_ini:
        query += " AND remessas.data_envio >= ?"; params.append(filtro_ini)
    if filtro_fim:
        query += " AND remessas.data_envio <= ?"; params.append(filtro_fim)
    query += " ORDER BY remessas.numero DESC"
    remessas_rows = db.execute(query, params).fetchall()

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Remessas"
    hf = PatternFill("solid", fgColor="F9E9DC")
    bold = Font(bold=True)
    center = Alignment(horizontal="center")

    ws.append(["REMESSAS — Casa Sanchez"])
    ws["A1"].font = Font(bold=True, size=12)
    ws.append([])

    cols = ["Nº Remessa", "Terceirizado", "Data Envio", "Status Pgto", "Observação",
            "Produto", "Cor/Estampa", "Serviço", "Qtd Enviada", "Qtd Retornada", "Pendente"]
    ws.append(cols)
    for cell in ws[3]:
        cell.font = bold; cell.fill = hf; cell.alignment = center

    for r in remessas_rows:
        itens = itens_da_remessa(db, r["id"])
        pago = remessa_paga(db, r["id"])
        for item in itens:
            ws.append([
                r["numero"],
                f"{r['terceirizado_codigo']} - {r['terceirizado_nome']}",
                r["data_envio"],
                "PAGO" if pago else "NÃO PAGO",
                r["observacao"],
                item["produto_descricao"],
                item["cor_descricao"],
                item["servico_descricao"],
                item["qtd_enviada"],
                item["qtd_retornada"],
                item["pendente"],
            ])

    col_widths = [12, 28, 14, 12, 30, 28, 18, 28, 14, 16, 12]
    for i, w in enumerate(col_widths, 1):
        ws.column_dimensions[openpyxl.utils.get_column_letter(i)].width = w

    output = io.BytesIO()
    wb.save(output); output.seek(0)
    return send_file(output, as_attachment=True, download_name="remessas.xlsx",
                     mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


@app.route("/remessas/<int:remessa_id>/imprimir")
def imprimir_remessa(remessa_id):
    db = get_db()
    remessa = db.execute(
        """SELECT remessas.*, terceirizados.nome AS terceirizado_nome, terceirizados.codigo AS terceirizado_codigo
           FROM remessas JOIN terceirizados ON terceirizados.id = remessas.terceirizado_id
           WHERE remessas.id = ?""",
        (remessa_id,),
    ).fetchone()
    if remessa is None:
        flash("Remessa não encontrada.", "erro")
        return redirect(url_for("remessas"))
    mps = db.execute("""
        SELECT mp.codigo, mp.descricao,
               SUM(pc.quantidade * ir.qtd_enviada) AS total
        FROM itens_remessa ir
        JOIN produto_composicao pc ON pc.produto_id = ir.produto_id
        JOIN materias_primas mp ON mp.id = pc.materia_prima_id
        WHERE ir.remessa_id = ?
        GROUP BY mp.id
        ORDER BY mp.descricao
    """, (remessa_id,)).fetchall()
    itens_impressao = sorted(itens_da_remessa(db, remessa_id), key=lambda x: x['produto_descricao'] or '')
    return render_template("remessa_imprimir.html", remessa=remessa, itens=itens_impressao, mps=mps)


# ---------------------------------------------------------------------------
# Itens de remessa (linhas individuais dentro de uma remessa)
# ---------------------------------------------------------------------------

@app.route("/itens-remessa/<int:item_id>")
def ver_item_remessa(item_id):
    db = get_db()
    item = db.execute(
        """SELECT itens_remessa.*, remessas.numero AS remessa_numero, remessas.data_envio AS data_envio,
                  terceirizados.nome AS terceirizado_nome,
                  produtos.codigo AS produto_codigo, produtos.descricao AS produto_descricao,
                  cores_estampas.codigo AS cor_codigo, cores_estampas.descricao AS cor_descricao,
                  GROUP_CONCAT(servicos.descricao, ', ') AS servico_descricao
           FROM itens_remessa
           JOIN remessas ON remessas.id = itens_remessa.remessa_id
           JOIN terceirizados ON terceirizados.id = remessas.terceirizado_id
           JOIN produtos ON produtos.id = itens_remessa.produto_id
           JOIN cores_estampas ON cores_estampas.id = itens_remessa.cor_estampa_id
           LEFT JOIN item_servicos_remessa ON item_servicos_remessa.item_remessa_id = itens_remessa.id
           LEFT JOIN servicos ON servicos.id = item_servicos_remessa.servico_id
           WHERE itens_remessa.id = ?
           GROUP BY itens_remessa.id""",
        (item_id,),
    ).fetchone()
    if item is None:
        flash("Item de remessa não encontrado.", "erro")
        return redirect(url_for("remessas"))
    retornos_do_item = db.execute(
        """SELECT itens_retorno.*, retornos.numero AS retorno_numero, retornos.data_retorno
           FROM itens_retorno
           JOIN retornos ON retornos.id = itens_retorno.retorno_id
           WHERE itens_retorno.item_remessa_id = ?""",
        (item_id,),
    ).fetchall()
    retornado = qtd_retornada(db, item_id)
    return render_template(
        "item_remessa_ver.html",
        item=item,
        produto_completo=f"{item['produto_codigo']}-{item['cor_descricao']}",
        retornos=retornos_do_item,
        retornado=retornado,
        pendente=item["qtd_enviada"] - retornado,
    )


@app.route("/itens-remessa/<int:item_id>/editar", methods=["GET", "POST"])
def editar_item_remessa(item_id):
    db = get_db()
    item = db.execute("SELECT * FROM itens_remessa WHERE id = ?", (item_id,)).fetchone()
    if item is None:
        flash("Item de remessa não encontrado.", "erro")
        return redirect(url_for("remessas"))
    if item_tem_retorno_pago(db, item_id):
        flash("Este item não pode mais ser alterado: o pagamento do período já foi confirmado.", "erro")
        return redirect(url_for("remessas"))
    retornado = qtd_retornada(db, item_id)
    if request.method == "POST":
        qtd_enviada = int(request.form.get("qtd_enviada", 0))
        novo_produto_id = int(request.form["produto_id"])
        novo_cor_id = int(request.form["cor_estampa_id"])
        muda_item = (
            novo_produto_id != item["produto_id"]
            or novo_cor_id != item["cor_estampa_id"]
        )
        if muda_item and retornado > 0:
            flash(
                "Não é possível alterar o Produto, Cor/Estampa ou Serviço deste item: já existem retornos lançados para ele.",
                "erro",
            )
            return render_template(
                "item_remessa_editar.html",
                item=item,
                produtos=db.execute("SELECT * FROM produtos ORDER BY descricao").fetchall(),
                cores_estampas=db.execute("SELECT * FROM cores_estampas ORDER BY descricao").fetchall(),
                servicos=db.execute("SELECT * FROM servicos ORDER BY descricao").fetchall(),
                total_itens_remessa=db.execute(
                    "SELECT COUNT(*) AS n FROM itens_remessa WHERE remessa_id = ?", (item["remessa_id"],)
                ).fetchone()["n"],
            )
        if qtd_enviada < retornado:
            flash(
                f"A quantidade enviada não pode ser menor do que o que já foi retornado neste item ({retornado}).",
                "erro",
            )
        elif qtd_enviada > 0:
            prioridade = request.form.get("prioridade", "").strip()
            previsao_entrega = request.form.get("previsao_entrega", "").strip() or None
            db.execute(
                """UPDATE itens_remessa SET produto_id = ?, cor_estampa_id = ?, qtd_enviada = ?, prioridade = ?, previsao_entrega = ?
                   WHERE id = ?""",
                (
                    request.form["produto_id"],
                    request.form["cor_estampa_id"],
                    qtd_enviada,
                    int(prioridade) if prioridade else None,
                    previsao_entrega,
                    item_id,
                ),
            )
            recalcular_finalizada(db, item_id)
            remessa_numero = db.execute(
                "SELECT numero FROM remessas WHERE id = ?", (item["remessa_id"],)
            ).fetchone()["numero"]
            registrar_historico(db, "remessas", item["remessa_id"], f"Item alterado na Remessa Nº {remessa_numero}")
            db.commit()
            return redirect(url_for("editar_remessa", remessa_id=item["remessa_id"]))
    produtos = db.execute("SELECT * FROM produtos ORDER BY descricao").fetchall()
    cores_estampas = db.execute("SELECT * FROM cores_estampas ORDER BY descricao").fetchall()
    servicos = db.execute("SELECT * FROM servicos ORDER BY descricao").fetchall()
    total_itens_remessa = db.execute(
        "SELECT COUNT(*) AS n FROM itens_remessa WHERE remessa_id = ?", (item["remessa_id"],)
    ).fetchone()["n"]
    return render_template(
        "item_remessa_editar.html",
        item=item,
        produtos=produtos,
        cores_estampas=cores_estampas,
        servicos=servicos,
        total_itens_remessa=total_itens_remessa,
    )


@app.route("/itens-remessa/<int:item_id>/excluir", methods=["POST"])
def excluir_item_remessa(item_id):
    db = get_db()
    item = db.execute("SELECT * FROM itens_remessa WHERE id = ?", (item_id,)).fetchone()
    if item is None:
        return redirect(url_for("remessas"))
    remessa_id = item["remessa_id"]
    em_uso = qtd_retornada(db, item_id) > 0
    if em_uso:
        flash("Não é possível excluir: já existem retornos vinculados a este item.", "erro")
    elif item_tem_retorno_pago(db, item_id):
        flash("Este item não pode mais ser excluído: o pagamento do período já foi confirmado.", "erro")
    else:
        remessa_numero = db.execute(
            "SELECT numero FROM remessas WHERE id = ?", (remessa_id,)
        ).fetchone()["numero"]
        db.execute("DELETE FROM item_servicos_remessa WHERE item_remessa_id = ?", (item_id,))
        db.execute("DELETE FROM itens_remessa WHERE id = ?", (item_id,))
        restantes = db.execute(
            "SELECT COUNT(*) AS n FROM itens_remessa WHERE remessa_id = ?", (remessa_id,)
        ).fetchone()["n"]
        if restantes == 0:
            db.execute("DELETE FROM remessas WHERE id = ?", (remessa_id,))
            registrar_historico(
                db, "remessas", remessa_id,
                f"Item removido e Remessa Nº {remessa_numero} excluída (ficou sem itens)"
            )
            db.commit()
            return redirect(url_for("remessas"))
        registrar_historico(db, "remessas", remessa_id, f"Item removido da Remessa Nº {remessa_numero}")
        db.commit()
    return redirect(url_for("editar_remessa", remessa_id=remessa_id))


# ---------------------------------------------------------------------------
# Retornos
# ---------------------------------------------------------------------------

def listar_remessas_abertas(db):
    """Lista os itens de remessa (Produto+Cor/Estampa+Serviço) com saldo pendente."""
    linhas = db.execute(
        """SELECT itens_remessa.id, itens_remessa.remessa_id, itens_remessa.qtd_enviada,
                  remessas.numero AS remessa_numero, remessas.terceirizado_id AS terceirizado_id,
                  produtos.codigo AS produto_codigo, produtos.descricao AS produto_descricao,
                  cores_estampas.descricao AS cor_descricao,
                  cores_estampas.foto AS cor_foto,
                  GROUP_CONCAT(servicos.descricao, ', ') AS servico_descricao
           FROM itens_remessa
           JOIN remessas ON remessas.id = itens_remessa.remessa_id
           JOIN produtos ON produtos.id = itens_remessa.produto_id
           JOIN cores_estampas ON cores_estampas.id = itens_remessa.cor_estampa_id
           LEFT JOIN item_servicos_remessa ON item_servicos_remessa.item_remessa_id = itens_remessa.id
           LEFT JOIN servicos ON servicos.id = item_servicos_remessa.servico_id
           GROUP BY itens_remessa.id
           ORDER BY remessas.numero, itens_remessa.id"""
    ).fetchall()

    resultado = []
    for l in linhas:
        pendente = l["qtd_enviada"] - qtd_retornada(db, l["id"])
        if pendente > 0:
            resultado.append({**dict(l), "pendente": pendente})
    return resultado


@app.route("/retornos")
def retornos():
    db = get_db()
    remessas_abertas = listar_remessas_abertas(db)
    terceirizados_com_pendencia_ids = {r["terceirizado_id"] for r in remessas_abertas}
    todos_terceirizados = db.execute("SELECT * FROM terceirizados ORDER BY nome").fetchall()
    terceirizados = [t for t in todos_terceirizados if t["id"] in terceirizados_com_pendencia_ids]

    filtro_terceirizado_id = request.args.get("filtro_terceirizado_id", "").strip()
    filtro_data_inicio = request.args.get("filtro_data_inicio", "").strip()
    filtro_data_fim = request.args.get("filtro_data_fim", "").strip()
    buscou = bool(request.args)

    historico_view = []
    if buscou:
        query = """SELECT retornos.*, terceirizados.nome AS terceirizado_nome
                   FROM retornos
                   JOIN terceirizados ON terceirizados.id = retornos.terceirizado_id
                   WHERE 1=1"""
        params = []
        if filtro_terceirizado_id:
            query += " AND retornos.terceirizado_id = ?"
            params.append(filtro_terceirizado_id)
        if filtro_data_inicio:
            query += " AND retornos.data_retorno >= ?"
            params.append(filtro_data_inicio)
        if filtro_data_fim:
            query += " AND retornos.data_retorno <= ?"
            params.append(filtro_data_fim)
        query += " ORDER BY retornos.numero DESC"

        historico = db.execute(query, params).fetchall()
        for ret in historico:
            itens = db.execute(
                """SELECT itens_retorno.*, remessas.numero AS remessa_numero,
                          produtos.codigo AS produto_codigo, produtos.descricao AS produto_descricao,
                          cores_estampas.descricao AS cor_descricao,
                          GROUP_CONCAT(servicos.descricao, ', ') AS servico_descricao
                   FROM itens_retorno
                   JOIN itens_remessa ON itens_remessa.id = itens_retorno.item_remessa_id
                   JOIN remessas ON remessas.id = itens_remessa.remessa_id
                   JOIN produtos ON produtos.id = itens_remessa.produto_id
                   JOIN cores_estampas ON cores_estampas.id = itens_remessa.cor_estampa_id
                   LEFT JOIN item_servicos_remessa ON item_servicos_remessa.item_remessa_id = itens_remessa.id
                   LEFT JOIN servicos ON servicos.id = item_servicos_remessa.servico_id
                   WHERE itens_retorno.retorno_id = ?
                   GROUP BY itens_retorno.id""",
                (ret["id"],),
            ).fetchall()
            pago = retorno_pago(db, ret["id"])
            historico_view.append({**dict(ret), "itens": itens, "pago": pago})

    return render_template(
        "retornos.html",
        terceirizados=terceirizados,
        todos_terceirizados=todos_terceirizados,
        remessas_abertas=remessas_abertas,
        historico=historico_view,
        buscou=buscou,
        proximo_numero=proximo_numero(db, "retornos"),
        hoje=date.today().isoformat(),
        filtro_terceirizado_id=filtro_terceirizado_id,
        filtro_data_inicio=filtro_data_inicio,
        filtro_data_fim=filtro_data_fim,
    )


@app.route("/retornos/novo", methods=["POST"])
def novo_retorno():
    db = get_db()
    terceirizado_id = request.form["terceirizado_id"]
    data_retorno = request.form["data_retorno"]
    item_ids = request.form.getlist("item_remessa_id")
    quantidades = request.form.getlist("qtd_retornada")

    itens_validos = []
    alocado_no_pedido = {}
    for item_id, qtd in zip(item_ids, quantidades):
        if not item_id or not qtd:
            continue
        qtd_int = int(qtd)
        if qtd_int <= 0:
            flash("A quantidade retornada deve ser maior que zero.", "erro")
            return redirect(url_for("retornos"))
        item = db.execute(
            """SELECT itens_remessa.*, remessas.numero AS remessa_numero
               FROM itens_remessa JOIN remessas ON remessas.id = itens_remessa.remessa_id
               WHERE itens_remessa.id = ?""",
            (item_id,),
        ).fetchone()
        if item is None:
            continue
        ja_alocado = alocado_no_pedido.get(item_id, 0)
        pendente = item["qtd_enviada"] - qtd_retornada(db, item_id) - ja_alocado
        if qtd_int > pendente:
            flash(
                f"A quantidade informada para a remessa Nº {item['remessa_numero']} ({qtd_int}) "
                f"é maior do que o saldo pendente desse item ({pendente}). Retorno não registrado.",
                "erro",
            )
            return redirect(url_for("retornos"))
        alocado_no_pedido[item_id] = ja_alocado + qtd_int
        itens_validos.append((item, qtd_int))

    if not itens_validos:
        flash("Informe ao menos um item com quantidade válida para registrar o retorno.", "erro")
        return redirect(url_for("retornos"))

    numero = proximo_numero(db, "retornos")
    observacao = request.form.get("observacao", "").strip()
    cur = db.execute(
        "INSERT INTO retornos (numero, terceirizado_id, data_retorno, observacao, usuario_nome) VALUES (?, ?, ?, ?, ?)",
        (numero, terceirizado_id, data_retorno, observacao, session.get("usuario_nome", "")),
    )
    retorno_id = cur.lastrowid

    for item, qtd_int in itens_validos:
        ja_retornado = qtd_retornada(db, item["id"])
        finalizado = 1 if (ja_retornado + qtd_int) >= item["qtd_enviada"] else 0
        db.execute(
            """INSERT INTO itens_retorno (retorno_id, item_remessa_id, qtd_retornada, finalizado)
               VALUES (?, ?, ?, ?)""",
            (retorno_id, item["id"], qtd_int, finalizado),
        )
        recalcular_finalizada(db, item["id"])

    registrar_historico(db, "retornos", retorno_id, f"Retorno Nº {numero} criado com {len(itens_validos)} item(ns)")
    db.commit()
    return redirect(url_for("confirmacao_retorno", retorno_id=retorno_id))


@app.route("/retornos/<int:retorno_id>/confirmacao")
def confirmacao_retorno(retorno_id):
    db = get_db()
    retorno = db.execute(
        """SELECT retornos.*, terceirizados.nome AS terceirizado_nome
           FROM retornos JOIN terceirizados ON terceirizados.id = retornos.terceirizado_id
           WHERE retornos.id = ?""",
        (retorno_id,),
    ).fetchone()
    if retorno is None:
        flash("Retorno não encontrado.", "erro")
        return redirect(url_for("retornos"))
    return render_template("retorno_confirmacao.html", retorno=retorno)


@app.route("/retornos/<int:retorno_id>")
def ver_retorno(retorno_id):
    db = get_db()
    retorno = db.execute(
        """SELECT retornos.*, terceirizados.nome AS terceirizado_nome
           FROM retornos JOIN terceirizados ON terceirizados.id = retornos.terceirizado_id
           WHERE retornos.id = ?""",
        (retorno_id,),
    ).fetchone()
    if retorno is None:
        flash("Retorno não encontrado.", "erro")
        return redirect(url_for("retornos"))
    itens = db.execute(
        """SELECT itens_retorno.*, remessas.numero AS remessa_numero,
                  produtos.codigo AS produto_codigo, produtos.descricao AS produto_descricao,
                  cores_estampas.descricao AS cor_descricao,
                  GROUP_CONCAT(servicos.descricao, ', ') AS servico_descricao
           FROM itens_retorno
           JOIN itens_remessa ON itens_remessa.id = itens_retorno.item_remessa_id
           JOIN remessas ON remessas.id = itens_remessa.remessa_id
           JOIN produtos ON produtos.id = itens_remessa.produto_id
           JOIN cores_estampas ON cores_estampas.id = itens_remessa.cor_estampa_id
           LEFT JOIN item_servicos_remessa ON item_servicos_remessa.item_remessa_id = itens_remessa.id
           LEFT JOIN servicos ON servicos.id = item_servicos_remessa.servico_id
           WHERE itens_retorno.retorno_id = ?
           GROUP BY itens_retorno.id""",
        (retorno_id,),
    ).fetchall()
    return render_template("retorno_ver.html", retorno=retorno, itens=itens)


@app.route("/retornos/<int:retorno_id>/editar", methods=["GET", "POST"])
def editar_retorno(retorno_id):
    if not tem_permissao("alterar_excluir_retorno"):
        flash("Você não tem permissão para editar retornos.", "erro")
        return redirect(url_for("retornos"))
    db = get_db()
    retorno = db.execute("SELECT * FROM retornos WHERE id = ?", (retorno_id,)).fetchone()
    if retorno is None:
        flash("Retorno não encontrado.", "erro")
        return redirect(url_for("retornos"))
    if retorno_pago(db, retorno_id):
        flash("Este retorno não pode mais ser alterado: o pagamento do período já foi confirmado.", "erro")
        return redirect(url_for("retornos"))
    if request.method == "POST":
        terceirizado_id = request.form.get("terceirizado_id")
        data_retorno = request.form.get("data_retorno", "").strip()
        observacao = request.form.get("observacao", "").strip()
        if terceirizado_id and data_retorno:
            db.execute(
                "UPDATE retornos SET terceirizado_id = ?, data_retorno = ?, observacao = ? WHERE id = ?",
                (terceirizado_id, data_retorno, observacao, retorno_id),
            )
            registrar_historico(db, "retornos", retorno_id, f"Retorno Nº {retorno['numero']} editado")
            db.commit()
            return redirect(url_for("retornos"))
    terceirizados = db.execute("SELECT * FROM terceirizados ORDER BY nome").fetchall()
    itens = db.execute(
        """SELECT itens_retorno.*, remessas.numero AS remessa_numero,
                  produtos.codigo AS produto_codigo, produtos.descricao AS produto_descricao,
                  cores_estampas.descricao AS cor_descricao,
                  GROUP_CONCAT(servicos.descricao, ', ') AS servico_descricao
           FROM itens_retorno
           JOIN itens_remessa ON itens_remessa.id = itens_retorno.item_remessa_id
           JOIN remessas ON remessas.id = itens_remessa.remessa_id
           JOIN produtos ON produtos.id = itens_remessa.produto_id
           JOIN cores_estampas ON cores_estampas.id = itens_remessa.cor_estampa_id
           LEFT JOIN item_servicos_remessa ON item_servicos_remessa.item_remessa_id = itens_remessa.id
           LEFT JOIN servicos ON servicos.id = item_servicos_remessa.servico_id
           WHERE itens_retorno.retorno_id = ?
           GROUP BY itens_retorno.id""",
        (retorno_id,),
    ).fetchall()
    return render_template(
        "retorno_editar.html", retorno=retorno, terceirizados=terceirizados, itens=itens
    )


@app.route("/retornos/<int:retorno_id>/excluir", methods=["POST"])
def excluir_retorno(retorno_id):
    if not tem_permissao("alterar_excluir_retorno"):
        flash("Você não tem permissão para excluir retornos.", "erro")
        return redirect(url_for("retornos"))
    db = get_db()
    if retorno_pago(db, retorno_id):
        flash("Este retorno não pode mais ser excluído: o pagamento do período já foi confirmado.", "erro")
        return redirect(url_for("retornos"))
    retorno = db.execute("SELECT numero FROM retornos WHERE id = ?", (retorno_id,)).fetchone()
    item_ids = [
        row["item_remessa_id"]
        for row in db.execute(
            "SELECT item_remessa_id FROM itens_retorno WHERE retorno_id = ?", (retorno_id,)
        ).fetchall()
    ]
    db.execute("DELETE FROM itens_retorno WHERE retorno_id = ?", (retorno_id,))
    db.execute("DELETE FROM retornos WHERE id = ?", (retorno_id,))
    for item_id in item_ids:
        recalcular_finalizada(db, item_id)
    if retorno:
        registrar_historico(db, "retornos", retorno_id, f"Retorno Nº {retorno['numero']} excluído")
    db.commit()
    return redirect(url_for("retornos"))


@app.route("/retornos/exportar-excel")
def exportar_retornos_excel():
    import io, openpyxl
    from openpyxl.styles import Font, PatternFill, Alignment

    db = get_db()
    filtro_terc = request.args.get("filtro_terceirizado_id", "").strip()
    filtro_ini  = request.args.get("filtro_data_inicio", "").strip()
    filtro_fim  = request.args.get("filtro_data_fim", "").strip()

    query = """
        SELECT retornos.*, terceirizados.nome AS terceirizado_nome, terceirizados.codigo AS terceirizado_codigo
        FROM retornos JOIN terceirizados ON terceirizados.id = retornos.terceirizado_id
        WHERE 1=1
    """
    params = []
    if filtro_terc:
        query += " AND retornos.terceirizado_id = ?"; params.append(filtro_terc)
    if filtro_ini:
        query += " AND retornos.data_retorno >= ?"; params.append(filtro_ini)
    if filtro_fim:
        query += " AND retornos.data_retorno <= ?"; params.append(filtro_fim)
    query += " ORDER BY retornos.numero DESC"
    retornos_rows = db.execute(query, params).fetchall()

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Retornos"
    hf = PatternFill("solid", fgColor="F9E9DC")
    bold = Font(bold=True)
    center = Alignment(horizontal="center")

    ws.append(["RETORNOS — Casa Sanchez"])
    ws["A1"].font = Font(bold=True, size=12)
    ws.append([])

    cols = ["Nº Retorno", "Terceirizado", "Data Retorno", "Observação",
            "Produto", "Cor/Estampa", "Serviço", "Nº Remessa", "Qtd Retornada", "Finalizado"]
    ws.append(cols)
    for cell in ws[3]:
        cell.font = bold; cell.fill = hf; cell.alignment = center

    for r in retornos_rows:
        itens = db.execute("""
            SELECT itens_retorno.*, remessas.numero AS remessa_numero,
                   produtos.codigo AS produto_codigo, produtos.descricao AS produto_descricao,
                   cores_estampas.descricao AS cor_descricao,
                   GROUP_CONCAT(servicos.descricao, ', ') AS servico_descricao
            FROM itens_retorno
            JOIN itens_remessa ON itens_remessa.id = itens_retorno.item_remessa_id
            JOIN remessas ON remessas.id = itens_remessa.remessa_id
            JOIN produtos ON produtos.id = itens_remessa.produto_id
            JOIN cores_estampas ON cores_estampas.id = itens_remessa.cor_estampa_id
            LEFT JOIN item_servicos_remessa ON item_servicos_remessa.item_remessa_id = itens_remessa.id
            LEFT JOIN servicos ON servicos.id = item_servicos_remessa.servico_id
            WHERE itens_retorno.retorno_id = ?
            GROUP BY itens_retorno.id
        """, (r["id"],)).fetchall()
        for item in itens:
            ws.append([
                r["numero"],
                f"{r['terceirizado_codigo']} - {r['terceirizado_nome']}",
                r["data_retorno"],
                r["observacao"],
                item["produto_descricao"],
                item["cor_descricao"],
                item["servico_descricao"],
                item["remessa_numero"],
                item["qtd_retornada"],
                "SIM" if item["finalizado"] else "NÃO",
            ])

    col_widths = [12, 28, 14, 30, 28, 18, 28, 14, 16, 12]
    for i, w in enumerate(col_widths, 1):
        ws.column_dimensions[openpyxl.utils.get_column_letter(i)].width = w

    output = io.BytesIO()
    wb.save(output); output.seek(0)
    return send_file(output, as_attachment=True, download_name="retornos.xlsx",
                     mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


@app.route("/retornos/<int:retorno_id>/imprimir")
def imprimir_retorno(retorno_id):
    db = get_db()
    retorno = db.execute(
        """SELECT retornos.*, terceirizados.nome AS terceirizado_nome, terceirizados.codigo AS terceirizado_codigo
           FROM retornos JOIN terceirizados ON terceirizados.id = retornos.terceirizado_id
           WHERE retornos.id = ?""",
        (retorno_id,),
    ).fetchone()
    if retorno is None:
        flash("Retorno não encontrado.", "erro")
        return redirect(url_for("retornos"))
    itens = db.execute(
        """SELECT itens_retorno.*,
                  remessas.numero AS remessa_numero,
                  produtos.codigo AS produto_codigo, produtos.descricao AS produto_descricao,
                  cores_estampas.descricao AS cor_descricao,
                  cores_estampas.foto AS cor_foto,
                  GROUP_CONCAT(servicos.descricao, ', ') AS servico_descricao
           FROM itens_retorno
           JOIN itens_remessa ON itens_remessa.id = itens_retorno.item_remessa_id
           JOIN remessas ON remessas.id = itens_remessa.remessa_id
           JOIN produtos ON produtos.id = itens_remessa.produto_id
           JOIN cores_estampas ON cores_estampas.id = itens_remessa.cor_estampa_id
           LEFT JOIN item_servicos_remessa ON item_servicos_remessa.item_remessa_id = itens_remessa.id
           LEFT JOIN servicos ON servicos.id = item_servicos_remessa.servico_id
           WHERE itens_retorno.retorno_id = ?
           GROUP BY itens_retorno.id""",
        (retorno_id,),
    ).fetchall()
    return render_template("retorno_imprimir.html", retorno=retorno, itens=itens)


# ---------------------------------------------------------------------------
# Fechamento mensal
# ---------------------------------------------------------------------------

def calcular_fechamento(db, data_inicio, data_fim, terceirizado_id):
    """O fechamento cruza Produto + Cor/Estampa + Serviço + Lote de Pagamento.
    Linhas do mesmo produto pagas em lotes diferentes aparecem separadas para
    permitir visualização financeira por evento de pagamento."""
    query = """SELECT itens_retorno.retorno_id AS retorno_id,
                      terceirizados.nome AS terceirizado_nome,
                      terceirizados.registrado AS terceirizado_registrado,
                      produtos.codigo AS produto_codigo, produtos.descricao AS produto_descricao,
                      cores_estampas.descricao AS cor_descricao,
                      servicos.descricao AS servico_descricao,
                      servicos.valor_com_registro, servicos.valor_sem_registro,
                      itens_retorno.qtd_retornada AS qtd,
                      pf.id AS pagamento_id, pf.data_pagamento
               FROM itens_retorno
               JOIN retornos ON retornos.id = itens_retorno.retorno_id
               JOIN itens_remessa ON itens_remessa.id = itens_retorno.item_remessa_id
               JOIN item_servicos_remessa ON item_servicos_remessa.item_remessa_id = itens_remessa.id
               JOIN servicos ON servicos.id = item_servicos_remessa.servico_id
               JOIN terceirizados ON terceirizados.id = retornos.terceirizado_id
               JOIN produtos ON produtos.id = itens_remessa.produto_id
               JOIN cores_estampas ON cores_estampas.id = itens_remessa.cor_estampa_id
               LEFT JOIN pagamentos_fechamento_retornos pfr ON pfr.retorno_id = retornos.id
               LEFT JOIN pagamentos_fechamento pf ON pf.id = pfr.pagamento_id
               WHERE retornos.data_retorno >= ? AND retornos.data_retorno <= ?"""
    params = [data_inicio, data_fim]
    if terceirizado_id:
        query += " AND terceirizados.id = ?"
        params.append(terceirizado_id)
    query += " ORDER BY terceirizados.nome, produtos.descricao"
    linhas = db.execute(query, params).fetchall()

    resumo = {}
    for l in linhas:
        preco = l["valor_com_registro"] if l["terceirizado_registrado"] else l["valor_sem_registro"]
        pagamento_id = l["pagamento_id"]
        data_pagamento = l["data_pagamento"]
        chave = (
            l["terceirizado_nome"],
            l["produto_codigo"],
            l["produto_descricao"],
            l["cor_descricao"],
            l["servico_descricao"],
            preco,
            pagamento_id,
            data_pagamento,
        )
        resumo[chave] = resumo.get(chave, 0) + l["qtd"]

    fechamento_linhas = []
    total_geral = 0
    for (terceirizado, produto_codigo, produto, cor, servico, preco, pagamento_id, data_pagamento), qtd in resumo.items():
        total = qtd * preco
        total_geral += total
        fechamento_linhas.append({
            "terceirizado": terceirizado,
            "produto": produto,
            "produto_codigo": produto_codigo,
            "cor": cor,
            "servico": servico,
            "qtd": qtd,
            "preco": preco,
            "total": total,
            "pago": pagamento_id is not None,
            "pagamento_id": pagamento_id,
            "data_pagamento": data_pagamento,
        })
    # Pendentes (data_pagamento=None → "") primeiro, depois PAGO por data cronológica
    fechamento_linhas.sort(key=lambda x: (x["terceirizado"], x["produto"], x["data_pagamento"] or ""))
    return fechamento_linhas, total_geral


def calcular_fechamento_por_retorno(db, data_inicio, data_fim, terceirizado_id):
    """Retorna lista de cards: um por retorno, com itens detalhados e total."""
    query = """SELECT retornos.id AS retorno_id,
                      retornos.numero AS retorno_numero,
                      retornos.data_retorno,
                      terceirizados.nome AS terceirizado_nome,
                      terceirizados.registrado AS terceirizado_registrado,
                      produtos.codigo AS produto_codigo,
                      produtos.descricao AS produto_descricao,
                      cores_estampas.descricao AS cor_descricao,
                      servicos.descricao AS servico_descricao,
                      servicos.valor_com_registro, servicos.valor_sem_registro,
                      itens_retorno.qtd_retornada AS qtd,
                      pf.id AS pagamento_id,
                      pf.data_pagamento
               FROM itens_retorno
               JOIN retornos ON retornos.id = itens_retorno.retorno_id
               JOIN itens_remessa ON itens_remessa.id = itens_retorno.item_remessa_id
               JOIN item_servicos_remessa ON item_servicos_remessa.item_remessa_id = itens_remessa.id
               JOIN servicos ON servicos.id = item_servicos_remessa.servico_id
               JOIN terceirizados ON terceirizados.id = retornos.terceirizado_id
               JOIN produtos ON produtos.id = itens_remessa.produto_id
               JOIN cores_estampas ON cores_estampas.id = itens_remessa.cor_estampa_id
               LEFT JOIN pagamentos_fechamento_retornos pfr ON pfr.retorno_id = retornos.id
               LEFT JOIN pagamentos_fechamento pf ON pf.id = pfr.pagamento_id
               WHERE retornos.data_retorno >= ? AND retornos.data_retorno <= ?
               AND terceirizados.id = ?
               ORDER BY retornos.data_retorno, retornos.numero"""
    linhas = db.execute(query, [data_inicio, data_fim, terceirizado_id]).fetchall()

    retornos_dict = {}
    for l in linhas:
        rid = l["retorno_id"]
        preco = l["valor_com_registro"] if l["terceirizado_registrado"] else l["valor_sem_registro"]
        if rid not in retornos_dict:
            retornos_dict[rid] = {
                "retorno_id": rid,
                "retorno_numero": l["retorno_numero"],
                "data_retorno": l["data_retorno"],
                "pago": l["pagamento_id"] is not None,
                "data_pagamento": l["data_pagamento"],
                "itens": [],
                "total": 0,
            }
        subtotal = l["qtd"] * preco
        retornos_dict[rid]["itens"].append({
            "produto_codigo": l["produto_codigo"],
            "produto": l["produto_descricao"],
            "cor": l["cor_descricao"],
            "servico": l["servico_descricao"],
            "qtd": l["qtd"],
            "preco": preco,
            "subtotal": subtotal,
        })
        retornos_dict[rid]["total"] += subtotal

    cards = sorted(retornos_dict.values(), key=lambda x: (x["data_retorno"], x["retorno_numero"]))
    total_geral = sum(c["total"] for c in cards)
    return cards, total_geral


@app.route("/fechamento")
def fechamento():
    db = get_db()
    hoje = date.today()
    data_inicio = request.args.get("data_inicio", hoje.replace(day=1).isoformat())
    data_fim = request.args.get("data_fim", hoje.isoformat())
    terceirizado_id = request.args.get("terceirizado_id", "").strip()
    buscou = bool(request.args)
    terceirizados = db.execute("""
        SELECT DISTINCT terceirizados.id, terceirizados.codigo, terceirizados.nome, terceirizados.registrado
        FROM terceirizados
        JOIN retornos ON retornos.terceirizado_id = terceirizados.id
        WHERE retornos.data_retorno >= ? AND retornos.data_retorno <= ?
        ORDER BY terceirizados.nome
    """, (data_inicio, data_fim)).fetchall()

    fechamento_linhas, total_geral = [], 0
    total_pago = total_pendente = 0
    tem_pendentes = False
    lotes_pagamento = []
    cards_retorno = []
    total_geral_cards = 0
    if buscou:
        fechamento_linhas, total_geral = calcular_fechamento(db, data_inicio, data_fim, terceirizado_id)
        total_pago = sum(l["total"] for l in fechamento_linhas if l["pago"])
        total_pendente = sum(l["total"] for l in fechamento_linhas if not l["pago"])
        tem_pendentes = any(not l["pago"] for l in fechamento_linhas)
        if terceirizado_id:
            cards_retorno, total_geral_cards = calcular_fechamento_por_retorno(db, data_inicio, data_fim, terceirizado_id)
        # Agrupa totais por lote de pagamento
        lotes_dict = {}
        for l in fechamento_linhas:
            pid = l["pagamento_id"]
            if pid is not None:
                if pid not in lotes_dict:
                    lotes_dict[pid] = {"id": pid, "data_pagamento": l["data_pagamento"], "total": 0}
                lotes_dict[pid]["total"] += l["total"]
        lotes_pagamento = sorted(lotes_dict.values(), key=lambda x: x["data_pagamento"])

    ajuste = {"credito": 0, "debito": 0, "observacoes": ""}
    if buscou and terceirizado_id:
        aj = db.execute(
            "SELECT credito, debito, observacoes FROM fechamento_ajustes WHERE terceirizado_id=? AND data_inicio=? AND data_fim=?",
            (terceirizado_id, data_inicio, data_fim)
        ).fetchone()
        if aj:
            ajuste = {"credito": aj["credito"], "debito": aj["debito"], "observacoes": aj["observacoes"]}

    return render_template(
        "fechamento.html",
        data_inicio=data_inicio,
        data_fim=data_fim,
        terceirizado_id=terceirizado_id,
        terceirizados=terceirizados,
        linhas=fechamento_linhas,
        total_geral=total_geral,
        total_pago=total_pago,
        total_pendente=total_pendente,
        tem_pendentes=tem_pendentes,
        lotes_pagamento=lotes_pagamento,
        buscou=buscou,
        cards_retorno=cards_retorno,
        total_geral_cards=total_geral_cards,
        ajuste=ajuste,
    )


@app.route("/fechamento/salvar-ajuste", methods=["POST"])
def salvar_ajuste_fechamento():
    db = get_db()
    data = request.get_json()
    terceirizado_id = str(data.get("terceirizado_id", "")).strip()
    data_inicio = str(data.get("data_inicio", "")).strip()
    data_fim = str(data.get("data_fim", "")).strip()
    credito = float(data.get("credito") or 0)
    debito = float(data.get("debito") or 0)
    observacoes = str(data.get("observacoes") or "").strip()
    if not (terceirizado_id and data_inicio and data_fim):
        return {"ok": False, "erro": "Parâmetros inválidos"}, 400
    existing = db.execute(
        "SELECT id FROM fechamento_ajustes WHERE terceirizado_id=? AND data_inicio=? AND data_fim=?",
        (terceirizado_id, data_inicio, data_fim)
    ).fetchone()
    if existing:
        db.execute(
            "UPDATE fechamento_ajustes SET credito=?, debito=?, observacoes=? WHERE id=?",
            (credito, debito, observacoes, existing["id"])
        )
    else:
        db.execute(
            "INSERT INTO fechamento_ajustes (terceirizado_id, data_inicio, data_fim, credito, debito, observacoes) VALUES (?, ?, ?, ?, ?, ?)",
            (terceirizado_id, data_inicio, data_fim, credito, debito, observacoes)
        )
    db.commit()
    return {"ok": True}


@app.route("/fechamento/pagar", methods=["POST"])
def marcar_pagamento():
    if not tem_permissao("alterar_excluir_fechamento"):
        flash("Você não tem permissão para confirmar pagamentos.", "erro")
        return redirect(url_for("fechamento"))
    db = get_db()
    terceirizado_id = request.form.get("terceirizado_id", "").strip()
    data_inicio = request.form.get("data_inicio", "").strip()
    data_fim = request.form.get("data_fim", "").strip()
    if not terceirizado_id or not data_inicio or not data_fim:
        flash("Selecione um terceirizado e o período para marcar o pagamento.", "erro")
        return redirect(url_for("fechamento", data_inicio=data_inicio, data_fim=data_fim))
    # Sempre cria um novo lote (sem INSERT OR IGNORE)
    cur = db.execute(
        "INSERT INTO pagamentos_fechamento (terceirizado_id, mes, data_pagamento) VALUES (?, ?, ?)",
        (terceirizado_id, data_inicio, date.today().isoformat()),
    )
    pagamento_id = cur.lastrowid
    # Inclui apenas retornos ainda não vinculados a nenhum lote
    retorno_ids = [
        r["id"]
        for r in db.execute(
            """SELECT id FROM retornos
               WHERE terceirizado_id = ? AND data_retorno >= ? AND data_retorno <= ?
               AND id NOT IN (SELECT retorno_id FROM pagamentos_fechamento_retornos)""",
            (terceirizado_id, data_inicio, data_fim),
        ).fetchall()
    ]
    for retorno_id in retorno_ids:
        db.execute(
            "INSERT OR IGNORE INTO pagamentos_fechamento_retornos (pagamento_id, retorno_id) VALUES (?, ?)",
            (pagamento_id, retorno_id),
        )
    terceirizado_nome = db.execute(
        "SELECT nome FROM terceirizados WHERE id = ?", (terceirizado_id,)
    ).fetchone()["nome"]
    registrar_historico(
        db, "fechamento", pagamento_id,
        f"Fechamento pago: {terceirizado_nome} — {data_inicio} a {data_fim} ({len(retorno_ids)} retorno(s))"
    )
    db.commit()
    flash(
        f"Novo lote de pagamento confirmado: {len(retorno_ids)} retorno(s) incluídos. "
        "Retornos lançados depois desta confirmação não entram automaticamente.",
        "sucesso",
    )
    return redirect(url_for("fechamento", data_inicio=data_inicio, data_fim=data_fim, terceirizado_id=terceirizado_id))


@app.route("/fechamento/desfazer-pagamento", methods=["POST"])
def desfazer_pagamento():
    if not tem_permissao("alterar_excluir_fechamento"):
        flash("Você não tem permissão para desfazer pagamentos.", "erro")
        return redirect(url_for("fechamento"))
    db = get_db()
    pagamento_id = request.form.get("pagamento_id", "").strip()
    terceirizado_id = request.form.get("terceirizado_id", "").strip()
    data_inicio = request.form.get("data_inicio", "").strip()
    data_fim = request.form.get("data_fim", "").strip()
    if pagamento_id:
        terc = db.execute("SELECT nome FROM terceirizados WHERE id = ?", (terceirizado_id,)).fetchone()
        db.execute("DELETE FROM pagamentos_fechamento_retornos WHERE pagamento_id = ?", (pagamento_id,))
        db.execute("DELETE FROM pagamentos_fechamento WHERE id = ?", (pagamento_id,))
        registrar_historico(
            db, "fechamento", pagamento_id,
            f"Fechamento desfeito: {terc['nome'] if terc else terceirizado_id} — {data_inicio} a {data_fim}"
        )
    db.commit()
    flash("Lote de pagamento desfeito. Os retornos deste lote foram liberados novamente.", "sucesso")
    return redirect(url_for("fechamento", data_inicio=data_inicio, data_fim=data_fim, terceirizado_id=terceirizado_id))


@app.route("/fechamento/imprimir")
def imprimir_fechamento():
    db = get_db()
    hoje = date.today()
    data_inicio = request.args.get("data_inicio", hoje.replace(day=1).isoformat())
    data_fim = request.args.get("data_fim", hoje.isoformat())
    terceirizado_id = request.args.get("terceirizado_id", "").strip()

    fechamento_linhas, total_geral = calcular_fechamento(db, data_inicio, data_fim, terceirizado_id)
    terceirizado_nome = None
    lotes_pagamento = []
    cards_retorno = []
    total_geral_cards = 0
    if terceirizado_id:
        t = db.execute("SELECT nome FROM terceirizados WHERE id = ?", (terceirizado_id,)).fetchone()
        terceirizado_nome = t["nome"] if t else None
        lotes_dict = {}
        for l in fechamento_linhas:
            pid = l["pagamento_id"]
            if pid is not None:
                if pid not in lotes_dict:
                    lotes_dict[pid] = {"id": pid, "data_pagamento": l["data_pagamento"], "total": 0}
                lotes_dict[pid]["total"] += l["total"]
        lotes_pagamento = sorted(lotes_dict.values(), key=lambda x: x["data_pagamento"])
        cards_retorno, total_geral_cards = calcular_fechamento_por_retorno(db, data_inicio, data_fim, terceirizado_id)

    ajuste = {"credito": 0, "debito": 0, "observacoes": ""}
    if terceirizado_id:
        aj = db.execute(
            "SELECT credito, debito, observacoes FROM fechamento_ajustes WHERE terceirizado_id=? AND data_inicio=? AND data_fim=?",
            (terceirizado_id, data_inicio, data_fim)
        ).fetchone()
        if aj:
            ajuste = {"credito": aj["credito"], "debito": aj["debito"], "observacoes": aj["observacoes"]}

    return render_template(
        "fechamento_imprimir.html",
        data_inicio=data_inicio,
        data_fim=data_fim,
        terceirizado_nome=terceirizado_nome,
        linhas=fechamento_linhas,
        total_geral=total_geral,
        lotes_pagamento=lotes_pagamento,
        cards_retorno=cards_retorno,
        total_geral_cards=total_geral_cards,
        ajuste=ajuste,
    )


@app.route("/fechamento/exportar-excel")
def exportar_fechamento_excel():
    import io
    import openpyxl
    from openpyxl.styles import Font, PatternFill, Alignment

    db = get_db()
    hoje = date.today()
    data_inicio = request.args.get("data_inicio", hoje.replace(day=1).isoformat())
    data_fim = request.args.get("data_fim", hoje.isoformat())
    terceirizado_id = request.args.get("terceirizado_id", "").strip()
    linhas, total_geral = calcular_fechamento(db, data_inicio, data_fim, terceirizado_id)
    total_pago = sum(l["total"] for l in linhas if l["pago"])
    total_pendente = sum(l["total"] for l in linhas if not l["pago"])

    periodo_label = f"{brdate(data_inicio)} a {brdate(data_fim)}"
    terceirizado_nome = ""
    if terceirizado_id:
        t = db.execute("SELECT nome FROM terceirizados WHERE id = ?", (terceirizado_id,)).fetchone()
        if t:
            terceirizado_nome = t["nome"]

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Fechamento"

    header_fill = PatternFill("solid", fgColor="F9E9DC")
    bold = Font(bold=True)
    center = Alignment(horizontal="center")

    ws.append([f"FECHAMENTO — Casa Sanchez — {periodo_label}" + (f" — {terceirizado_nome}" if terceirizado_nome else "")])
    ws["A1"].font = Font(bold=True, size=12)
    ws.append([])

    colunas = ["Terceirizado", "Código", "Produto", "Cor/Estampa", "Serviço", "Qtde", "Preço Unit. (R$)", "Total (R$)", "Status"]
    ws.append(colunas)
    for cell in ws[3]:
        cell.font = bold
        cell.fill = header_fill
        cell.alignment = center

    for l in linhas:
        ws.append([
            l["terceirizado"], l["produto_codigo"], l["produto"],
            l["cor"], l["servico"], l["qtd"],
            float(l["preco"]), float(l["total"]),
            (f"PAGO ({l['data_pagamento']})") if l["pago"] else "PENDENTE",
        ])

    ws.append([])
    ws.append(["", "", "", "", "", "", "Total já pago:", float(total_pago), ""])
    ws.append(["", "", "", "", "", "", "Total pendente:", float(total_pendente), ""])
    ws.append(["", "", "", "", "", "", "Total geral:", float(total_geral), ""])
    for row in ws.iter_rows(min_row=ws.max_row - 2, max_row=ws.max_row):
        for cell in row:
            if cell.column in (7, 8):
                cell.font = bold

    col_widths = [22, 10, 28, 18, 28, 8, 18, 16, 12]
    for i, w in enumerate(col_widths, start=1):
        ws.column_dimensions[openpyxl.utils.get_column_letter(i)].width = w

    output = io.BytesIO()
    wb.save(output)
    output.seek(0)
    nome_arquivo = f"fechamento_{data_inicio}_a_{data_fim}" + (f"_{terceirizado_nome.replace(' ', '_')}" if terceirizado_nome else "") + ".xlsx"
    return send_file(output, as_attachment=True, download_name=nome_arquivo,
                     mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


@app.route("/fechamento/resumo-por-terceirizado")
def resumo_fechamento_por_terceirizado():
    db = get_db()
    hoje = date.today()
    data_inicio = request.args.get("data_inicio", hoje.replace(day=1).isoformat())
    data_fim = request.args.get("data_fim", hoje.isoformat())
    terceirizado_id = request.args.get("terceirizado_id", "").strip()

    # Descobre quais terceirizados têm retornos no período
    if terceirizado_id:
        terc_rows = db.execute(
            "SELECT id, nome FROM terceirizados WHERE id = ?", (terceirizado_id,)
        ).fetchall()
    else:
        terc_rows = db.execute(
            """SELECT DISTINCT terceirizados.id, terceirizados.nome
               FROM terceirizados
               JOIN retornos ON retornos.terceirizado_id = terceirizados.id
               WHERE retornos.data_retorno >= ? AND retornos.data_retorno <= ?
               ORDER BY terceirizados.nome""",
            (data_inicio, data_fim),
        ).fetchall()

    resumos = []
    for t in terc_rows:
        cards, total = calcular_fechamento_por_retorno(db, data_inicio, data_fim, t["id"])
        if cards:
            total_pago = sum(c["total"] for c in cards if c["pago"])
            total_pendente = sum(c["total"] for c in cards if not c["pago"])
            resumos.append({
                "terceirizado": t["nome"],
                "cards": cards,
                "total": total,
                "total_pago": total_pago,
                "total_pendente": total_pendente,
            })

    return render_template("fechamento_resumo_terceirizado.html", data_inicio=data_inicio, data_fim=data_fim, resumos=resumos)


# ---------------------------------------------------------------------------
# Importação em massa via planilha Excel
# ---------------------------------------------------------------------------

@app.route("/importar-cadastros", methods=["GET", "POST"])
def importar_cadastros():
    import io
    try:
        import openpyxl
    except ImportError:
        flash("Biblioteca openpyxl não encontrada. Instale com: pip install openpyxl", "erro")
        return redirect(url_for("cadastros"))

    if request.method == "GET":
        return render_template("importar_cadastros.html")

    arquivo = request.files.get("planilha")
    if not arquivo or not arquivo.filename.endswith(".xlsx"):
        flash("Envie um arquivo .xlsx válido.", "erro")
        return redirect(url_for("importar_cadastros"))

    try:
        wb = openpyxl.load_workbook(io.BytesIO(arquivo.read()), data_only=True)
    except Exception as e:
        flash(f"Erro ao abrir o arquivo: {e}", "erro")
        return redirect(url_for("importar_cadastros"))

    db = get_db()
    resultados = []

    def proc(aba_nome, col_esperadas):
        """Retorna lista de dicts com os dados da aba, ignorando linha 4 (cabeçalho) e linhas em branco."""
        if aba_nome not in wb.sheetnames:
            return []
        ws = wb[aba_nome]
        rows = []
        for row in ws.iter_rows(min_row=5, values_only=True):
            vals = [str(v).strip() if v is not None else "" for v in row[:col_esperadas]]
            if all(v == "" for v in vals):
                continue
            if len(vals[0]) > 50:  # ignora linhas de rodapé/nota
                continue
            rows.append(vals)
        return rows

    # ── Catálogo de Cores / Estampas ─────────────────────────────────────────
    ok_cc = skip_cc = 0
    for ln, (descricao,) in enumerate(proc("0-Catalogo_Cores", 1), start=5):
        descricao = descricao.upper()
        if not descricao:
            continue
        try:
            db.execute("INSERT INTO catalogo_cores (descricao) VALUES (?)", (descricao,))
            ok_cc += 1
        except sqlite3.IntegrityError:
            skip_cc += 1
    if ok_cc or skip_cc:
        resultados.append(("info", f"Catálogo de Cores: {ok_cc} inserida(s), {skip_cc} já existia(m)."))

    # ── Catálogo de Serviços ─────────────────────────────────────────────────
    ok_cs = skip_cs = 0
    for ln, (descricao,) in enumerate(proc("0b-Catalogo_Servicos", 1), start=5):
        descricao = descricao.upper()
        if not descricao:
            continue
        try:
            db.execute("INSERT INTO catalogo_servicos (descricao) VALUES (?)", (descricao,))
            ok_cs += 1
        except sqlite3.IntegrityError:
            skip_cs += 1
    if ok_cs or skip_cs:
        resultados.append(("info", f"Catálogo de Serviços: {ok_cs} inserida(s), {skip_cs} já existia(m)."))

    # ── Produtos ─────────────────────────────────────────────────────────────
    ok_p = err_p = skip_p = 0
    for ln, (codigo, descricao) in enumerate(proc("2-Produtos", 2), start=5):
        if not codigo or not descricao:
            err_p += 1
            resultados.append(("erro", f"Produtos linha {ln}: Código e Descrição são obrigatórios."))
            continue
        try:
            db.execute("INSERT INTO produtos (codigo, descricao) VALUES (?, ?)", (codigo, descricao))
            ok_p += 1
        except sqlite3.IntegrityError:
            skip_p += 1
    if ok_p or skip_p or err_p:
        resultados.append(("info", f"Produtos: {ok_p} inserido(s), {skip_p} já existia(m), {err_p} erro(s)."))

    # ── Prestadores ──────────────────────────────────────────────────────────
    ok_t = err_t = skip_t = 0
    for ln, vals in enumerate(proc("1-Prestadores", 4), start=5):
        codigo, nome = vals[0], vals[1]
        telefone = vals[2] if len(vals) > 2 else ""
        registrado_raw = vals[3] if len(vals) > 3 else "1"
        if not codigo or not nome:
            err_t += 1
            resultados.append(("erro", f"Prestadores linha {ln}: Código e Nome são obrigatórios."))
            continue
        registrado = 0 if str(registrado_raw).strip() == "0" else 1
        try:
            db.execute("INSERT INTO terceirizados (codigo, nome, telefone, registrado) VALUES (?, ?, ?, ?)",
                       (codigo, nome, telefone or None, registrado))
            ok_t += 1
        except sqlite3.IntegrityError:
            db.execute("UPDATE terceirizados SET nome=?, telefone=?, registrado=? WHERE codigo=?",
                       (nome, telefone or None, registrado, codigo))
            skip_t += 1
    if ok_t or skip_t or err_t:
        resultados.append(("info", f"Prestadores: {ok_t} inserido(s), {skip_t} já existia(m), {err_t} erro(s)."))

    # ── Cores / Estampas ─────────────────────────────────────────────────────
    ok_c = err_c = skip_c = 0
    for ln, (codigo, produto_codigo, descricao) in enumerate(proc("3-Cores_Estampas", 3), start=5):
        if not produto_codigo and not descricao:
            continue  # linha vazia ou só com sugestão de código cinza — ignorar
        if not codigo or not produto_codigo or not descricao:
            err_c += 1
            resultados.append(("erro", f"Cores linha {ln}: todos os campos são obrigatórios."))
            continue
        prod = db.execute("SELECT id FROM produtos WHERE codigo = ?", (produto_codigo,)).fetchone()
        if not prod:
            err_c += 1
            resultados.append(("erro", f"Cores linha {ln}: produto '{produto_codigo}' não encontrado."))
            continue
        try:
            db.execute("INSERT INTO cores_estampas (codigo, produto_id, descricao) VALUES (?, ?, ?)",
                       (codigo, prod["id"], descricao))
            ok_c += 1
        except sqlite3.IntegrityError:
            skip_c += 1
    if ok_c or skip_c or err_c:
        resultados.append(("info", f"Cores/Estampas: {ok_c} inserida(s), {skip_c} já existia(m), {err_c} erro(s)."))

    # ── Serviços ─────────────────────────────────────────────────────────────
    ok_s = err_s = skip_s = 0
    for ln, vals in enumerate(proc("4-Servicos", 5), start=5):
        codigo, produto_codigo, descricao = vals[0], vals[1], vals[2]
        valor_com_raw = vals[3] if len(vals) > 3 else ""
        valor_sem_raw = vals[4] if len(vals) > 4 else ""
        if not produto_codigo and not descricao:
            continue  # linha vazia ou só com sugestão de código cinza — ignorar
        if not codigo or not produto_codigo or not descricao:
            err_s += 1
            resultados.append(("erro", f"Serviços linha {ln}: todos os campos são obrigatórios."))
            continue
        try:
            valor_com = float(str(valor_com_raw).replace(",", "."))
        except (ValueError, TypeError):
            err_s += 1
            resultados.append(("erro", f"Serviços linha {ln}: valor inválido (use número com ponto, ex: 2.50)."))
            continue
        # valor_sem_registro é opcional — se vazio usa o mesmo valor
        try:
            valor_sem = float(str(valor_sem_raw).replace(",", ".")) if valor_sem_raw else valor_com
        except (ValueError, TypeError):
            valor_sem = valor_com
        prod = db.execute("SELECT id FROM produtos WHERE codigo = ?", (produto_codigo,)).fetchone()
        if not prod:
            err_s += 1
            resultados.append(("erro", f"Serviços linha {ln}: produto '{produto_codigo}' não encontrado."))
            continue
        try:
            db.execute(
                "INSERT INTO servicos (codigo, produto_id, descricao, valor_com_registro, valor_sem_registro) VALUES (?, ?, ?, ?, ?)",
                (codigo, prod["id"], descricao, valor_com, valor_sem))
            ok_s += 1
        except sqlite3.IntegrityError:
            skip_s += 1
    if ok_s or skip_s or err_s:
        resultados.append(("info", f"Serviços: {ok_s} inserido(s), {skip_s} já existia(m), {err_s} erro(s)."))

    # ── Aba 5-Composicao_MP ────────────────────────────────────────────────
    ws_comp = wb["5-Composicao_MP"] if "5-Composicao_MP" in wb.sheetnames else None
    if ws_comp:
        ok_c = skip_c = err_c = 0
        for ln, row in enumerate(ws_comp.iter_rows(min_row=5, values_only=True), start=5):
            produto_codigo = str(row[0]).strip() if row[0] else ""
            mp_codigo      = str(row[1]).strip() if row[1] else ""
            mp_descricao   = str(row[2]).strip() if row[2] else ""
            quantidade_raw = row[3]
            if not produto_codigo or not mp_codigo or not mp_descricao or quantidade_raw is None:
                continue
            try:
                quantidade = float(str(quantidade_raw).replace(",", "."))
            except ValueError:
                err_c += 1
                resultados.append(("erro", f"Composição linha {ln}: quantidade inválida '{quantidade_raw}'."))
                continue
            prod = db.execute("SELECT id FROM produtos WHERE codigo = ?", (produto_codigo,)).fetchone()
            if not prod:
                err_c += 1
                resultados.append(("erro", f"Composição linha {ln}: produto '{produto_codigo}' não encontrado."))
                continue
            db.execute("INSERT OR IGNORE INTO materias_primas (codigo, descricao) VALUES (?, ?)", (mp_codigo, mp_descricao))
            mp = db.execute("SELECT id FROM materias_primas WHERE codigo = ?", (mp_codigo,)).fetchone()
            try:
                db.execute(
                    "INSERT INTO produto_composicao (produto_id, materia_prima_id, quantidade) VALUES (?, ?, ?)",
                    (prod["id"], mp["id"], quantidade))
                ok_c += 1
            except sqlite3.IntegrityError:
                db.execute(
                    "UPDATE produto_composicao SET quantidade = ? WHERE produto_id = ? AND materia_prima_id = ?",
                    (quantidade, prod["id"], mp["id"]))
                skip_c += 1
        if ok_c or skip_c or err_c:
            resultados.append(("info", f"Composição MP: {ok_c} inserido(s), {skip_c} atualizado(s), {err_c} erro(s)."))

    db.commit()
    return render_template("importar_cadastros.html", resultados=resultados)


# ---------------------------------------------------------------------------
# Cadastro de Matérias-Primas
# ---------------------------------------------------------------------------

@app.route("/cadastros/materias-primas")
def cadastros_materias_primas():
    db = get_db()
    mps = db.execute("SELECT * FROM materias_primas ORDER BY codigo").fetchall()
    codigos_cmp = [int(m['codigo'][3:]) for m in mps if m['codigo'].upper().startswith('CMP') and m['codigo'][3:].isdigit()]
    proximo_cmp = f"CMP{max(codigos_cmp) + 1}" if codigos_cmp else "CMP1"
    return render_template("cadastro_materias_primas.html", mps=mps, proximo_cmp=proximo_cmp)


@app.route("/cadastros/materia-prima/adicionar", methods=["POST"])
def materia_prima_adicionar():
    db = get_db()
    codigo    = request.form.get("codigo", "").strip()
    descricao = request.form.get("descricao", "").strip()
    unidade   = request.form.get("unidade", "UN").strip().upper() or "UN"
    if not codigo or not descricao:
        flash("Informe o código e a descrição da matéria-prima.", "erro")
    else:
        try:
            db.execute(
                "INSERT INTO materias_primas (codigo, descricao, unidade) VALUES (?, ?, ?)",
                (codigo, descricao, unidade),
            )
            db.commit()
            flash("Matéria-prima adicionada.", "sucesso")
        except sqlite3.IntegrityError:
            flash(f'Já existe uma matéria-prima com o código "{codigo}".', "erro")
    return redirect(url_for("cadastros_materias_primas"))


@app.route("/cadastros/materia-prima/<int:mp_id>/editar", methods=["POST"])
def materia_prima_editar(mp_id):
    db = get_db()
    descricao = request.form.get("descricao", "").strip()
    unidade   = request.form.get("unidade", "UN").strip().upper() or "UN"
    if not descricao:
        flash("Descrição não pode ser vazia.", "erro")
        return redirect(url_for("cadastros_materias_primas"))
    db.execute("UPDATE materias_primas SET descricao = ?, unidade = ? WHERE id = ?",
               (descricao, unidade, mp_id))
    db.commit()
    flash("Matéria-prima atualizada. Todas as composições vinculadas refletem a alteração automaticamente.", "ok")
    return redirect(url_for("cadastros_materias_primas"))


# ---------------------------------------------------------------------------
# Cadastro de Fornecedores
# ---------------------------------------------------------------------------

@app.route("/cadastros/fornecedores")
def cadastros_fornecedores():
    db = get_db()
    fornecedores = db.execute("SELECT * FROM fornecedores ORDER BY codigo").fetchall()
    return render_template("cadastro_fornecedores.html", fornecedores=fornecedores)


@app.route("/cadastros/fornecedor/adicionar", methods=["POST"])
def fornecedor_adicionar():
    db = get_db()
    codigo = request.form.get("codigo", "").strip()
    nome = request.form.get("nome_razao_social", "").strip()
    if not codigo or not nome:
        flash("Código e Nome/Razão Social são obrigatórios.", "erro")
        return redirect(url_for("cadastros_fornecedores"))
    try:
        db.execute(
            "INSERT INTO fornecedores (codigo, nome_razao_social, telefone_empresa, nome_representante, telefone_representante) VALUES (?,?,?,?,?)",
            (codigo, nome,
             request.form.get("telefone_empresa", "").strip() or None,
             request.form.get("nome_representante", "").strip() or None,
             request.form.get("telefone_representante", "").strip() or None)
        )
        db.commit()
        flash("Fornecedor cadastrado.", "ok")
    except Exception:
        flash("Código já existe.", "erro")
    return redirect(url_for("cadastros_fornecedores"))


@app.route("/cadastros/fornecedor/<int:forn_id>/editar", methods=["POST"])
def fornecedor_editar(forn_id):
    db = get_db()
    nome = request.form.get("nome_razao_social", "").strip()
    if not nome:
        flash("Nome/Razão Social é obrigatório.", "erro")
        return redirect(url_for("cadastros_fornecedores"))
    db.execute(
        "UPDATE fornecedores SET nome_razao_social=?, telefone_empresa=?, nome_representante=?, telefone_representante=? WHERE id=?",
        (nome,
         request.form.get("telefone_empresa", "").strip() or None,
         request.form.get("nome_representante", "").strip() or None,
         request.form.get("telefone_representante", "").strip() or None,
         forn_id)
    )
    db.commit()
    flash("Fornecedor atualizado.", "ok")
    return redirect(url_for("cadastros_fornecedores"))


@app.route("/cadastros/fornecedor/<int:forn_id>/excluir", methods=["POST"])
def fornecedor_excluir(forn_id):
    db = get_db()
    ids_cols = ["fornecedor1_id", "fornecedor2_id", "fornecedor3_id", "fornecedor4_id", "fornecedor5_id"]
    where = " OR ".join(f"{c}=?" for c in ids_cols)
    vinculado = db.execute(f"SELECT id FROM planos_corte WHERE {where}", [forn_id] * 5).fetchone()
    if vinculado:
        flash("Este fornecedor está vinculado a um ou mais planos de corte e não pode ser excluído.", "erro")
        return redirect(url_for("cadastros_fornecedores"))
    db.execute("DELETE FROM fornecedores WHERE id=?", (forn_id,))
    db.commit()
    flash("Fornecedor excluído.", "ok")
    return redirect(url_for("cadastros_fornecedores"))


# ---------------------------------------------------------------------------
# Cronometragem de Corte
# ---------------------------------------------------------------------------

def _format_hhmm(total_min):
    if total_min is None:
        return ""
    h = int(total_min) // 60
    m = int(total_min) % 60
    return f"{h:02d}:{m:02d}"


@app.route("/produtos/<int:produto_id>/cronometragem", methods=["GET", "POST"])
def produto_cronometragem(produto_id):
    db = get_db()
    produto = db.execute("SELECT * FROM produtos WHERE id = ?", (produto_id,)).fetchone()
    if not produto:
        flash("Produto não encontrado.", "erro")
        return redirect(url_for("cadastros_produtos"))

    if request.method == "POST":
        for n in (1, 2, 3):
            hora_inicio = request.form.get(f"hora_inicio_{n}", "").strip() or None
            hora_fim    = request.form.get(f"hora_fim_{n}",    "").strip() or None
            qtd         = request.form.get(f"qtd_{n}",         "").strip() or None
            pessoas     = request.form.get(f"pessoas_{n}",     "").strip() or None
            data_med    = request.form.get(f"data_{n}",        "").strip() or None
            nomes       = request.form.get(f"nomes_{n}",       "").strip() or None
            t_h, t_m = 0, 0
            if hora_inicio and hora_fim:
                try:
                    hi_h, hi_m = map(int, hora_inicio.split(":"))
                    hf_h, hf_m = map(int, hora_fim.split(":"))
                    total_min = (hf_h * 60 + hf_m) - (hi_h * 60 + hi_m)
                    if total_min < 0:
                        total_min += 24 * 60  # atravessou meia-noite
                    t_h, t_m = divmod(total_min, 60)
                except ValueError:
                    pass
            db.execute("""
                INSERT INTO cronometragem_corte
                    (produto_id, numero, tempo_horas, tempo_minutos, qtd_cortada, num_pessoas,
                     data_medicao, nomes_pessoas, hora_inicio, hora_fim)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(produto_id, numero) DO UPDATE SET
                    tempo_horas=excluded.tempo_horas, tempo_minutos=excluded.tempo_minutos,
                    qtd_cortada=excluded.qtd_cortada, num_pessoas=excluded.num_pessoas,
                    data_medicao=excluded.data_medicao, nomes_pessoas=excluded.nomes_pessoas,
                    hora_inicio=excluded.hora_inicio, hora_fim=excluded.hora_fim
            """, (produto_id, n, t_h, t_m, qtd or None, pessoas or None, data_med, nomes,
                  hora_inicio, hora_fim))
        db.commit()
        flash("Cronometragem salva.", "ok")
        return redirect(url_for("produto_cronometragem", produto_id=produto_id))

    rows = {r["numero"]: r for r in db.execute(
        "SELECT * FROM cronometragem_corte WHERE produto_id = ? ORDER BY numero", (produto_id,)
    ).fetchall()}

    medidas = []
    for n in (1, 2, 3):
        r = rows.get(n)
        total_min = (r["tempo_horas"] * 60 + r["tempo_minutos"]) if r else 0
        medidas.append({
            "numero":       n,
            "tempo_str":    _format_hhmm(total_min) if (r and (r["tempo_horas"] or r["tempo_minutos"])) else "",
            "qtd_cortada":  r["qtd_cortada"]  if r else "",
            "num_pessoas":  r["num_pessoas"]  if r else "",
            "data_medicao": r["data_medicao"] if r else "",
            "nomes_pessoas": r["nomes_pessoas"] or "" if r else "",
            "hora_inicio":  r["hora_inicio"]  or "" if r else "",
            "hora_fim":     r["hora_fim"]     or "" if r else "",
        })

    media = _calcular_media_cronometragem(medidas)
    return render_template("produto_cronometragem.html", produto=produto,
                           medidas=medidas, media=media)


@app.route("/produtos/cronometragem/importar-excel", methods=["POST"])
def importar_cronometragem_excel():
    import io, openpyxl
    from datetime import datetime, date as dt_date, time as dt_time

    f = request.files.get("arquivo")
    if not f or not f.filename.endswith(".xlsx"):
        flash("Selecione um arquivo .xlsx válido.", "erro")
        return redirect(request.referrer or url_for("cadastros_produtos"))

    db = get_db()
    produtos_map = {r["codigo"]: r["id"] for r in db.execute("SELECT id, codigo FROM produtos").fetchall()}

    try:
        wb = openpyxl.load_workbook(io.BytesIO(f.read()), data_only=True)
    except Exception:
        flash("Arquivo inválido ou corrompido.", "erro")
        return redirect(request.referrer or url_for("cadastros_produtos"))

    ws = wb.active
    atualizados, erros = 0, []

    def _para_hora_str(val):
        if isinstance(val, dt_time):
            return val.strftime("%H:%M")
        if isinstance(val, float):
            total = round(val * 24 * 60)
            return f"{total // 60:02d}:{total % 60:02d}"
        if isinstance(val, str) and val.strip():
            return val.strip()[:5]
        return None

    for i, row in enumerate(ws.iter_rows(min_row=2, values_only=True), start=2):
        if not any(row):
            continue
        codigo   = str(row[0]).strip() if row[0] is not None else ""
        num_raw  = row[2]
        if not codigo or num_raw is None:
            continue
        try:
            numero = int(num_raw)
        except (ValueError, TypeError):
            continue
        if numero not in (1, 2, 3):
            continue
        produto_id = produtos_map.get(codigo)
        if not produto_id:
            erros.append(f"Linha {i}: código '{codigo}' não encontrado")
            continue

        # Data
        data_str = None
        dv = row[3]
        if isinstance(dv, (datetime, dt_date)):
            d = dv.date() if isinstance(dv, datetime) else dv
            data_str = d.strftime("%Y-%m-%d")
        elif isinstance(dv, str) and dv.strip():
            try:
                d2, m2, a2 = dv.strip().split("/")
                data_str = f"{a2}-{m2}-{d2}"
            except Exception:
                pass

        hora_inicio = _para_hora_str(row[4])
        hora_fim    = _para_hora_str(row[5])

        # Calcular tempo a partir de hora_inicio e hora_fim
        t_h, t_m = 0, 0
        if hora_inicio and hora_fim:
            try:
                hi_h, hi_m = map(int, hora_inicio.split(":"))
                hf_h, hf_m = map(int, hora_fim.split(":"))
                diff = (hf_h * 60 + hf_m) - (hi_h * 60 + hi_m)
                if diff < 0:
                    diff += 24 * 60
                t_h, t_m = divmod(diff, 60)
            except Exception:
                pass
        else:
            # Fallback: usar coluna Tempo se preenchida
            tv = row[6]
            if isinstance(tv, dt_time):
                t_h, t_m = tv.hour, tv.minute
            elif isinstance(tv, float):
                total = round(tv * 24 * 60)
                t_h, t_m = divmod(total, 60)
            elif isinstance(tv, str) and tv.strip():
                try:
                    t_h, t_m = map(int, tv.strip().split(":"))
                except Exception:
                    pass

        qtd    = int(row[7]) if row[7] is not None else None
        pessoas = int(row[8]) if row[8] is not None else None
        nomes  = str(row[9]).strip() if row[9] is not None else None

        db.execute("""
            INSERT INTO cronometragem_corte
                (produto_id, numero, tempo_horas, tempo_minutos, qtd_cortada, num_pessoas,
                 data_medicao, nomes_pessoas, hora_inicio, hora_fim)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(produto_id, numero) DO UPDATE SET
                tempo_horas=excluded.tempo_horas, tempo_minutos=excluded.tempo_minutos,
                qtd_cortada=excluded.qtd_cortada, num_pessoas=excluded.num_pessoas,
                data_medicao=excluded.data_medicao, nomes_pessoas=excluded.nomes_pessoas,
                hora_inicio=excluded.hora_inicio, hora_fim=excluded.hora_fim
        """, (produto_id, numero, t_h, t_m, qtd, pessoas, data_str, nomes, hora_inicio, hora_fim))
        atualizados += 1

    db.commit()
    msg = f"{atualizados} medição(ões) importada(s) com sucesso."
    if erros:
        flash(msg + " Atenção: " + "; ".join(erros[:5]), "erro")
    else:
        flash(msg, "ok")
    return redirect(request.referrer or url_for("cadastros_produtos"))


@app.route("/produtos/cronometragem/exportar-excel")
def exportar_cronometragem_excel():
    import io, openpyxl
    from openpyxl.styles import Font, PatternFill, Alignment, Protection
    from openpyxl.styles.fills import PatternFill
    from datetime import date as dt_date, time as dt_time

    def _parse_date(s):
        if not s:
            return None
        try:
            a, m, d = s.split("-")
            return dt_date(int(a), int(m), int(d))
        except Exception:
            return None

    def _parse_time(s):
        if not s:
            return None
        try:
            h, m = s.split(":")
            return dt_time(int(h), int(m))
        except Exception:
            return None

    db = get_db()
    produtos = db.execute("SELECT id, codigo, descricao FROM produtos ORDER BY codigo").fetchall()
    rows_por_produto = {}
    for row in db.execute("SELECT * FROM cronometragem_corte ORDER BY produto_id, numero").fetchall():
        rows_por_produto.setdefault(row["produto_id"], {})[row["numero"]] = row

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Cronometragem"

    fill_header  = PatternFill("solid", fgColor="F9E9DC")
    fill_tempo   = PatternFill("solid", fgColor="EDF4E8")  # verde claro = calculado
    bold         = Font(bold=True)
    bold_verde   = Font(bold=True, color="2E6B1F")
    center       = Alignment(horizontal="center", vertical="center")

    cabecalho = ["Código", "Produto", "Medição Nº", "Data", "Hora Inicial", "Hora Final", "Tempo (HH:MM)", "Qtde Cortada", "Nº Pessoas", "Nomes dos Cortadores"]
    for col, titulo in enumerate(cabecalho, 1):
        c = ws.cell(row=1, column=col, value=titulo)
        c.font = bold
        c.fill = fill_header
        c.alignment = center
    # Cabeçalho Tempo com destaque verde
    ws.cell(row=1, column=7).font = bold_verde

    linha = 2
    for p in produtos:
        cron = rows_por_produto.get(p["id"], {})
        for n in (1, 2, 3):
            r = cron.get(n)

            # Coluna A - Código
            ws.cell(row=linha, column=1, value=p["codigo"])
            # Coluna B - Produto
            ws.cell(row=linha, column=2, value=p["descricao"])
            # Coluna C - Medição Nº
            c = ws.cell(row=linha, column=3, value=n)
            c.alignment = center
            # Coluna D - Data (tipo data, formato DD/MM/YYYY)
            c = ws.cell(row=linha, column=4, value=_parse_date(r["data_medicao"] if r else None))
            c.number_format = "DD/MM/YYYY"
            c.alignment = center
            # Coluna E - Hora Inicial (tipo hora, formato HH:MM)
            c = ws.cell(row=linha, column=5, value=_parse_time(r["hora_inicio"] if r else None))
            c.number_format = "HH:MM"
            c.alignment = center
            # Coluna F - Hora Final (tipo hora, formato HH:MM)
            c = ws.cell(row=linha, column=6, value=_parse_time(r["hora_fim"] if r else None))
            c.number_format = "HH:MM"
            c.alignment = center
            # Coluna G - Tempo calculado: fórmula MOD(F-E,1) trata meia-noite
            c = ws.cell(row=linha, column=7,
                        value=f'=IF(AND(E{linha}<>"",F{linha}<>""),MOD(F{linha}-E{linha},1),"")')
            c.number_format = "HH:MM"
            c.alignment = center
            c.fill = fill_tempo
            c.font = Font(bold=True, color="2E6B1F")
            # Coluna H - Qtde Cortada
            ws.cell(row=linha, column=8,
                    value=r["qtd_cortada"] if r and r["qtd_cortada"] else None)
            # Coluna I - Nº Pessoas
            ws.cell(row=linha, column=9,
                    value=r["num_pessoas"] if r and r["num_pessoas"] else None)
            # Coluna J - Nomes
            ws.cell(row=linha, column=10,
                    value=r["nomes_pessoas"] if r and r["nomes_pessoas"] else None)

            linha += 1

    col_widths = [14, 36, 12, 14, 13, 13, 15, 14, 12, 40]
    for i, w in enumerate(col_widths, 1):
        ws.column_dimensions[openpyxl.utils.get_column_letter(i)].width = w

    output = io.BytesIO()
    wb.save(output)
    output.seek(0)
    return send_file(output, as_attachment=True, download_name="cronometragem_corte.xlsx",
                     mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


def _calcular_media_cronometragem(medidas):
    validas = [m for m in medidas if m["tempo_str"]]
    if not validas:
        return None
    total_min = 0
    total_qtd = 0
    total_pessoas = 0
    n_qtd = 0
    n_pessoas = 0
    for m in validas:
        parts = m["tempo_str"].split(":")
        total_min += int(parts[0]) * 60 + int(parts[1])  # HH:MM → total minutes
        if m["qtd_cortada"]:
            total_qtd += int(m["qtd_cortada"])
            n_qtd += 1
        if m["num_pessoas"]:
            total_pessoas += int(m["num_pessoas"])
            n_pessoas += 1
    count = len(validas)
    avg_min = total_min / count
    avg_qtd = round(total_qtd / n_qtd, 1) if n_qtd else None
    avg_pessoas = round(total_pessoas / n_pessoas, 1) if n_pessoas else None
    pcs_hora = round((avg_qtd / (avg_min / 60)), 1) if (avg_qtd and avg_min) else None
    return {
        "tempo_str": _format_hhmm(round(avg_min)),
        "qtd_cortada": avg_qtd,
        "num_pessoas": avg_pessoas,
        "pcs_hora": pcs_hora,
    }


# ---------------------------------------------------------------------------
# Histórico de alterações
# ---------------------------------------------------------------------------

@app.route("/historico")
def historico():
    db = get_db()
    filtro_tabela = request.args.get("filtro_tabela", "").strip()
    filtro_usuario = request.args.get("filtro_usuario", "").strip()
    filtro_data_inicio = request.args.get("filtro_data_inicio", "").strip()
    filtro_data_fim = request.args.get("filtro_data_fim", "").strip()

    query = "SELECT * FROM historico WHERE 1=1"
    params = []
    if filtro_tabela:
        query += " AND tabela = ?"
        params.append(filtro_tabela)
    if filtro_usuario:
        query += " AND usuario_nome LIKE ?"
        params.append(f"%{filtro_usuario}%")
    if filtro_data_inicio:
        query += " AND date(data_hora) >= ?"
        params.append(filtro_data_inicio)
    if filtro_data_fim:
        query += " AND date(data_hora) <= ?"
        params.append(filtro_data_fim)
    query += " ORDER BY id DESC LIMIT 500"

    registros = db.execute(query, params).fetchall()
    tabelas_disponiveis = [r["tabela"] for r in db.execute(
        "SELECT DISTINCT tabela FROM historico ORDER BY tabela"
    ).fetchall()]
    return render_template(
        "historico.html",
        registros=registros,
        tabelas_disponiveis=tabelas_disponiveis,
        filtro_tabela=filtro_tabela,
        filtro_usuario=filtro_usuario,
        filtro_data_inicio=filtro_data_inicio,
        filtro_data_fim=filtro_data_fim,
        hoje=date.today().isoformat(),
    )


# ---------------------------------------------------------------------------
# Composição de Produtos (Ficha Técnica de MP)
# ---------------------------------------------------------------------------

@app.route("/produtos/<int:produto_id>/composicao", methods=["GET", "POST"])
def produto_composicao(produto_id):
    db = get_db()
    produto = db.execute("SELECT * FROM produtos WHERE id = ?", (produto_id,)).fetchone()
    if not produto:
        flash("Produto não encontrado.", "erro")
        return redirect(url_for("cadastros_produtos"))

    if request.method == "POST":
        acao = request.form.get("acao")

        if acao == "adicionar":
            mp_id_str  = request.form.get("mp_id", "").strip()
            qtd_str    = request.form.get("quantidade", "").strip().replace(",", ".")
            try:
                mp_id_add = int(mp_id_str)
                qtd_add   = float(qtd_str)
                if qtd_add <= 0:
                    raise ValueError
            except ValueError:
                flash("Quantidade inválida.", "erro")
                return redirect(url_for("produto_composicao", produto_id=produto_id))
            try:
                db.execute(
                    "INSERT INTO produto_composicao (produto_id, materia_prima_id, quantidade) VALUES (?,?,?)",
                    (produto_id, mp_id_add, qtd_add))
                db.commit()
                flash("Matéria-prima adicionada à composição.", "ok")
            except sqlite3.IntegrityError:
                flash("Essa matéria-prima já está na composição.", "erro")

        elif acao == "editar":
            mp_id_str = request.form.get("mp_id", "").strip()
            qtd_str   = request.form.get("quantidade", "").strip().replace(",", ".")
            try:
                mp_id_ed = int(mp_id_str)
                qtd_ed   = float(qtd_str)
                if qtd_ed <= 0:
                    raise ValueError
            except ValueError:
                flash("Quantidade inválida.", "erro")
                return redirect(url_for("produto_composicao", produto_id=produto_id))
            db.execute(
                "UPDATE produto_composicao SET quantidade = ? WHERE produto_id = ? AND materia_prima_id = ?",
                (qtd_ed, produto_id, mp_id_ed))
            db.commit()
            flash("Quantidade atualizada.", "ok")

        elif acao == "remover":
            mp_id_str = request.form.get("mp_id", "").strip()
            try:
                mp_id_rm = int(mp_id_str)
            except ValueError:
                flash("Item inválido.", "erro")
                return redirect(url_for("produto_composicao", produto_id=produto_id))
            db.execute(
                "DELETE FROM produto_composicao WHERE produto_id = ? AND materia_prima_id = ?",
                (produto_id, mp_id_rm))
            db.commit()
            flash("Item removido da composição.", "ok")

        return redirect(url_for("produto_composicao", produto_id=produto_id))

    itens = db.execute("""
        SELECT mp.id AS mp_id, mp.codigo, mp.descricao, mp.unidade, pc.quantidade
        FROM produto_composicao pc
        JOIN materias_primas mp ON pc.materia_prima_id = mp.id
        WHERE pc.produto_id = ?
        ORDER BY mp.descricao
    """, (produto_id,)).fetchall()
    todas_mps = db.execute(
        "SELECT id, codigo, descricao, unidade FROM materias_primas ORDER BY descricao"
    ).fetchall()
    return render_template("produto_composicao.html", produto=produto,
                           itens=itens, todas_mps=todas_mps)


@app.route("/remessas/<int:remessa_id>/materias-primas")
def remessa_materias_primas(remessa_id):
    db = get_db()
    remessa = db.execute("""
        SELECT r.*, t.nome AS terceirizado_nome, t.codigo AS terceirizado_codigo
        FROM remessas r JOIN terceirizados t ON r.terceirizado_id = t.id
        WHERE r.id = ?
    """, (remessa_id,)).fetchone()
    if not remessa:
        flash("Remessa não encontrada.", "erro")
        return redirect(url_for("remessas"))
    mps = db.execute("""
        SELECT mp.codigo, mp.descricao, mp.unidade,
               SUM(pc.quantidade * ir.qtd_enviada) AS total
        FROM itens_remessa ir
        JOIN produto_composicao pc ON pc.produto_id = ir.produto_id
        JOIN materias_primas mp ON mp.id = pc.materia_prima_id
        WHERE ir.remessa_id = ?
        GROUP BY mp.id
        ORDER BY mp.codigo
    """, (remessa_id,)).fetchall()
    # Itens da remessa para contexto
    itens = db.execute("""
        SELECT p.codigo AS produto_codigo, p.descricao AS produto_descricao,
               ce.descricao AS cor_descricao,
               GROUP_CONCAT(s.descricao, ', ') AS servico_descricao,
               ir.qtd_enviada
        FROM itens_remessa ir
        JOIN produtos p ON ir.produto_id = p.id
        JOIN cores_estampas ce ON ir.cor_estampa_id = ce.id
        LEFT JOIN item_servicos_remessa isr ON isr.item_remessa_id = ir.id
        LEFT JOIN servicos s ON s.id = isr.servico_id
        WHERE ir.remessa_id = ?
        GROUP BY ir.id
        ORDER BY ir.prioridade, ir.id
    """, (remessa_id,)).fetchall()
    return render_template("remessa_materias_primas.html", remessa=remessa, mps=mps, itens=itens)


@app.route("/produtos/<int:produto_id>/plano-corte", methods=["GET", "POST"])
def produto_plano_corte(produto_id):
    db = get_db()
    produto = db.execute("SELECT * FROM produtos WHERE id = ?", (produto_id,)).fetchone()
    if not produto:
        flash("Produto não encontrado.", "erro")
        return redirect(url_for("cadastros_produtos"))
    if request.method == "POST":
        def _forn_id(n):
            v = request.form.get(f"fornecedor{n}_id", "").strip()
            return int(v) if v else None
        campos = {
            "tipo_tecido":        request.form.get("tipo_tecido", "").strip() or None,
            "fornecedor1_id":     _forn_id(1),
            "fornecedor2_id":     _forn_id(2),
            "fornecedor3_id":     _forn_id(3),
            "fornecedor4_id":     _forn_id(4),
            "fornecedor5_id":     _forn_id(5),
            "marca":              request.form.get("marca", "").strip() or None,
            "colecao":            request.form.get("colecao", "").strip() or None,
            "tamanho_final":      request.form.get("tamanho_final", "").strip() or None,
            "largura_tecido":     request.form.get("largura_tecido") or None,
            "comprimento_enfesto":request.form.get("comprimento_enfesto") or None,
            "largura_corte_cm":   request.form.get("largura_corte_cm") or None,
            "comprimento_corte_cm":request.form.get("comprimento_corte_cm") or None,
            "tecido_dobrado":     1 if request.form.get("tecido_dobrado") == "1" else 0,
            "tipo_ziper":         request.form.get("tipo_ziper", "").strip() or None,
            "puxadas_min":        request.form.get("puxadas_min") or None,
            "puxadas_max":        request.form.get("puxadas_max") or None,
            "formato_produto":    request.form.get("formato_produto", "retangular"),
            "diametro_cm":        request.form.get("diametro_cm") or None,
            "qtd_redondas_por_retangular": request.form.get("qtd_redondas_por_retangular") or 1,
            "observacoes":        request.form.get("observacoes", "").strip() or None,
            "tem_frente_fundo":   1 if request.form.get("tem_frente_fundo") == "1" else 0,
            "largura_frente_cm":  request.form.get("largura_frente_cm") or None,
            "comprimento_frente_cm": request.form.get("comprimento_frente_cm") or None,
            "largura_fundo_cm":   request.form.get("largura_fundo_cm") or None,
            "comprimento_fundo_cm":  request.form.get("comprimento_fundo_cm") or None,
            "largura_fundo_menor_cm":  request.form.get("largura_fundo_menor_cm") or None,
            "comprimento_fundo_menor_cm": request.form.get("comprimento_fundo_menor_cm") or None,
        }
        plano_atual = db.execute("SELECT foto_produto FROM planos_corte WHERE produto_id = ?", (produto_id,)).fetchone()
        arquivo = request.files.get("foto_produto")
        if arquivo and arquivo.filename:
            ext = Path(arquivo.filename).suffix.lower()
            if ext in EXTENSOES_FOTO:
                nome = f"plano_{produto_id}_foto_produto{ext}"
                arquivo.save(FOTOS_PLANO_DIR / nome)
                campos["foto_produto"] = nome
            else:
                campos["foto_produto"] = plano_atual["foto_produto"] if plano_atual else None
        else:
            campos["foto_produto"] = plano_atual["foto_produto"] if plano_atual else None

        existente = db.execute("SELECT id FROM planos_corte WHERE produto_id = ?", (produto_id,)).fetchone()
        if existente:
            db.execute("""
                UPDATE planos_corte SET tipo_tecido=?,
                fornecedor1_id=?, fornecedor2_id=?, fornecedor3_id=?, fornecedor4_id=?, fornecedor5_id=?,
                marca=?, colecao=?, tamanho_final=?, largura_tecido=?, comprimento_enfesto=?,
                largura_corte_cm=?, comprimento_corte_cm=?, tecido_dobrado=?,
                tipo_ziper=?, puxadas_min=?, puxadas_max=?, formato_produto=?, diametro_cm=?,
                qtd_redondas_por_retangular=?, observacoes=?, foto_produto=?,
                tem_frente_fundo=?, largura_frente_cm=?, comprimento_frente_cm=?,
                largura_fundo_cm=?, comprimento_fundo_cm=?,
                largura_fundo_menor_cm=?, comprimento_fundo_menor_cm=?
                WHERE produto_id=?
            """, (campos["tipo_tecido"],
                  campos["fornecedor1_id"], campos["fornecedor2_id"], campos["fornecedor3_id"],
                  campos["fornecedor4_id"], campos["fornecedor5_id"],
                  campos["marca"], campos["colecao"], campos["tamanho_final"],
                  campos["largura_tecido"], campos["comprimento_enfesto"],
                  campos["largura_corte_cm"], campos["comprimento_corte_cm"], campos["tecido_dobrado"],
                  campos["tipo_ziper"], campos["puxadas_min"], campos["puxadas_max"],
                  campos["formato_produto"], campos["diametro_cm"],
                  campos["qtd_redondas_por_retangular"],
                  campos["observacoes"], campos["foto_produto"],
                  campos["tem_frente_fundo"], campos["largura_frente_cm"], campos["comprimento_frente_cm"],
                  campos["largura_fundo_cm"], campos["comprimento_fundo_cm"],
                  campos["largura_fundo_menor_cm"], campos["comprimento_fundo_menor_cm"], produto_id))
        else:
            db.execute("""
                INSERT INTO planos_corte (produto_id, tipo_tecido,
                fornecedor1_id, fornecedor2_id, fornecedor3_id, fornecedor4_id, fornecedor5_id,
                marca, colecao, tamanho_final, largura_tecido, comprimento_enfesto,
                largura_corte_cm, comprimento_corte_cm, tecido_dobrado,
                tipo_ziper, puxadas_min, puxadas_max, formato_produto, diametro_cm,
                qtd_redondas_por_retangular, observacoes, foto_produto,
                tem_frente_fundo, largura_frente_cm, comprimento_frente_cm,
                largura_fundo_cm, comprimento_fundo_cm,
                largura_fundo_menor_cm, comprimento_fundo_menor_cm)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """, (produto_id, campos["tipo_tecido"],
                  campos["fornecedor1_id"], campos["fornecedor2_id"], campos["fornecedor3_id"],
                  campos["fornecedor4_id"], campos["fornecedor5_id"],
                  campos["marca"], campos["colecao"], campos["tamanho_final"],
                  campos["largura_tecido"], campos["comprimento_enfesto"],
                  campos["largura_corte_cm"], campos["comprimento_corte_cm"], campos["tecido_dobrado"],
                  campos["tipo_ziper"], campos["puxadas_min"], campos["puxadas_max"],
                  campos["formato_produto"], campos["diametro_cm"],
                  campos["qtd_redondas_por_retangular"],
                  campos["observacoes"], campos["foto_produto"],
                  campos["tem_frente_fundo"], campos["largura_frente_cm"], campos["comprimento_frente_cm"],
                  campos["largura_fundo_cm"], campos["comprimento_fundo_cm"],
                  campos["largura_fundo_menor_cm"], campos["comprimento_fundo_menor_cm"]))
        db.commit()
        flash("Plano de corte salvo.", "ok")
        return redirect(url_for("produto_plano_corte", produto_id=produto_id))
    plano = db.execute("""
        SELECT pc.*,
               COALESCE(f1.nome_razao_social, pc.fornecedor1) AS forn1_label,
               COALESCE(f2.nome_razao_social, pc.fornecedor2) AS forn2_label,
               COALESCE(f3.nome_razao_social, pc.fornecedor3) AS forn3_label,
               f4.nome_razao_social AS forn4_label,
               f5.nome_razao_social AS forn5_label
        FROM planos_corte pc
        LEFT JOIN fornecedores f1 ON f1.id = pc.fornecedor1_id
        LEFT JOIN fornecedores f2 ON f2.id = pc.fornecedor2_id
        LEFT JOIN fornecedores f3 ON f3.id = pc.fornecedor3_id
        LEFT JOIN fornecedores f4 ON f4.id = pc.fornecedor4_id
        LEFT JOIN fornecedores f5 ON f5.id = pc.fornecedor5_id
        WHERE pc.produto_id = ?
    """, (produto_id,)).fetchone()
    materias_primas = db.execute("SELECT codigo, descricao FROM materias_primas ORDER BY codigo").fetchall()
    fornecedores = db.execute("SELECT * FROM fornecedores ORDER BY codigo").fetchall()
    composicao = db.execute("""
        SELECT mp.codigo, mp.descricao, pc.quantidade
        FROM produto_composicao pc
        JOIN materias_primas mp ON mp.id = pc.materia_prima_id
        WHERE pc.produto_id = ?
        ORDER BY mp.descricao
    """, (produto_id,)).fetchall()
    cron_rows = {r["numero"]: r for r in db.execute(
        "SELECT * FROM cronometragem_corte WHERE produto_id = ? ORDER BY numero", (produto_id,)
    ).fetchall()}
    cron_medidas = []
    for n in (1, 2, 3):
        r = cron_rows.get(n)
        total_min = (r["tempo_horas"] * 60 + r["tempo_minutos"]) if r else 0
        cron_medidas.append({
            "numero": n,
            "tempo_str": _format_hhmm(total_min) if (r and (r["tempo_horas"] or r["tempo_minutos"])) else "",
            "qtd_cortada": r["qtd_cortada"] if r else "",
            "num_pessoas": r["num_pessoas"] if r else "",
            "data_medicao": r["data_medicao"] if r else "",
            "nomes_pessoas": r["nomes_pessoas"] or "" if r else "",
        })
    cron_media = _calcular_media_cronometragem(cron_medidas)
    return render_template("produto_plano_corte.html", produto=produto, plano=plano,
                           materias_primas=materias_primas, fornecedores=fornecedores,
                           composicao=composicao,
                           cron_medidas=cron_medidas, cron_media=cron_media)


# ---------------------------------------------------------------------------
# Backup do banco de dados
# ---------------------------------------------------------------------------

@app.route("/backups")
def backups():
    BACKUP_DIR.mkdir(exist_ok=True)
    arquivos = sorted(BACKUP_DIR.glob("*.db"), key=lambda p: p.stat().st_mtime, reverse=True)
    lista = [
        {
            "nome": p.name,
            "tamanho_kb": round(p.stat().st_size / 1024, 1),
            "data": datetime.fromtimestamp(p.stat().st_mtime).strftime("%d/%m/%Y %H:%M"),
        }
        for p in arquivos
    ]
    return render_template("backups.html", backups=lista)


@app.route("/backups/novo", methods=["POST"])
def novo_backup():
    BACKUP_DIR.mkdir(exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    destino = BACKUP_DIR / f"controle_remessa_{timestamp}.db"
    shutil.copy2(DB_PATH, destino)
    flash(f"Backup criado com sucesso: {destino.name}", "sucesso")
    return redirect(url_for("backups"))


@app.route("/backups/<nome>/download")
def download_backup(nome):
    return send_from_directory(BACKUP_DIR, nome, as_attachment=True)


# ---------------------------------------------------------------------------
# Ajuda
# ---------------------------------------------------------------------------

@app.route("/ajuda")
def ajuda():
    return render_template("ajuda.html")


# ---------------------------------------------------------------------------
# Download da planilha modelo gerada dinamicamente (com dados do banco)
# ---------------------------------------------------------------------------

@app.route("/planilha-modelo/download")
def download_planilha_modelo():
    import io
    import re
    import openpyxl
    from openpyxl.styles import PatternFill, Font, Alignment, Border, Side
    from openpyxl.utils import get_column_letter

    COR_CABEC  = "1A1A2E"
    COR_OPC    = "2D4059"
    COR_TITULO = "E94560"
    COR_ALT1   = "FFFFFF"
    COR_ALT2   = "F0F4FF"
    COR_VERDE  = "D6F0DC"
    FONTE_BRANCA = Font(color="FFFFFF", bold=True, size=10)
    NLINHAS = 200

    def borda_fina():
        s = Side(style="thin", color="CCCCCC")
        return Border(left=s, right=s, top=s, bottom=s)

    def cabec(ws, col, texto, obrigatorio=True, largura=22):
        cor = COR_CABEC if obrigatorio else COR_OPC
        c = ws.cell(row=4, column=col, value=texto)
        c.fill = PatternFill("solid", fgColor=cor)
        c.font = FONTE_BRANCA
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        c.border = borda_fina()
        ws.column_dimensions[get_column_letter(col)].width = largura

    def titulo_aba(ws, texto, subtexto):
        ws.row_dimensions[1].height = 30
        ws.row_dimensions[2].height = 14
        ws.row_dimensions[3].height = 48
        c = ws.cell(row=1, column=1, value=texto)
        c.font = Font(color=COR_TITULO, bold=True, size=14)
        c.alignment = Alignment(vertical="center")
        c2 = ws.cell(row=3, column=1, value=subtexto)
        c2.font = Font(color="444444", size=9, italic=True)
        c2.fill = PatternFill("solid", fgColor="FFF8DC")
        c2.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)

    def zebrar(ws, linha, ncols):
        cor = COR_ALT2 if linha % 2 == 0 else COR_ALT1
        for col in range(1, ncols + 1):
            c = ws.cell(row=linha, column=col)
            c.fill = PatternFill("solid", fgColor=cor)
            c.border = borda_fina()
            c.alignment = Alignment(vertical="center")

    def preencher_verde(ws, ln, ncols):
        for col in range(1, ncols + 1):
            ws.cell(ln, col).fill = PatternFill("solid", fgColor=COR_VERDE)
            ws.cell(ln, col).border = borda_fina()
            ws.cell(ln, col).alignment = Alignment(vertical="center")

    db = get_db()
    wb = openpyxl.Workbook()

    # ── ABA 0: Catálogo de Cores
    ws0 = wb.active
    ws0.title = "0-Catalogo_Cores"
    ws0.freeze_panes = "A5"
    titulo_aba(ws0, "CATALOGO DE CORES / ESTAMPAS",
        "Descricao: nome unico da cor ou estampa (ex: AZUL ROYAL, FLORAL VERAO).   "
        "Nomes duplicados serao ignorados na importacao.   "
        "Nao altere a linha 4 (cabecalho). Preencha a partir da linha 5.")
    cabec(ws0, 1, "DESCRICAO *", largura=40)
    rows0 = db.execute("SELECT descricao FROM catalogo_cores ORDER BY descricao").fetchall()
    for i, row in enumerate(rows0):
        ln = 5 + i
        ws0.cell(ln, 1, row["descricao"])
        preencher_verde(ws0, ln, 1)
    inicio0 = 5 + len(rows0)
    for ln in range(inicio0, inicio0 + NLINHAS):
        zebrar(ws0, ln, 1)

    # ── ABA 0b: Catálogo de Serviços
    ws0b = wb.create_sheet("0b-Catalogo_Servicos")
    ws0b.freeze_panes = "A5"
    titulo_aba(ws0b, "CATALOGO DE SERVICOS",
        "Descricao: nome unico do servico (ex: COSTURA E OVERLOQUE COMPLETO).   "
        "Nomes duplicados serao ignorados na importacao.   "
        "Nao altere a linha 4 (cabecalho). Preencha a partir da linha 5.")
    cabec(ws0b, 1, "DESCRICAO *", largura=50)
    rows0b = db.execute("SELECT descricao FROM catalogo_servicos ORDER BY descricao").fetchall()
    for i, row in enumerate(rows0b):
        ln = 5 + i
        ws0b.cell(ln, 1, row["descricao"])
        preencher_verde(ws0b, ln, 1)
    inicio0b = 5 + len(rows0b)
    for ln in range(inicio0b, inicio0b + NLINHAS):
        zebrar(ws0b, ln, 1)

    # ── ABA 1: Prestadores
    ws1 = wb.create_sheet("1-Prestadores")
    ws1.freeze_panes = "A5"
    titulo_aba(ws1, "PRESTADORES DE SERVICO (Terceirizados)",
        "Codigo: unico.   Nome: nome completo.   Telefone: opcional.   "
        "Registrado: 1 = com registro, 0 = sem registro.   Nao altere a linha 4. Preencha a partir da linha 5.")
    ws1.merge_cells("A3:D3")
    cabec(ws1, 1, "CODIGO *", largura=14)
    cabec(ws1, 2, "NOME *", largura=32)
    cabec(ws1, 3, "TELEFONE", obrigatorio=False, largura=20)
    cabec(ws1, 4, "REGISTRADO *", largura=14)
    rows1 = db.execute("SELECT codigo, nome, telefone, registrado FROM terceirizados ORDER BY codigo").fetchall()
    for i, row in enumerate(rows1):
        ln = 5 + i
        ws1.cell(ln, 1, row["codigo"])
        ws1.cell(ln, 2, row["nome"])
        ws1.cell(ln, 3, row["telefone"] or "")
        ws1.cell(ln, 4, row["registrado"])
        preencher_verde(ws1, ln, 4)
    inicio1 = 5 + len(rows1)
    for ln in range(inicio1, inicio1 + NLINHAS):
        zebrar(ws1, ln, 4)

    # ── ABA 2: Produtos
    ws2 = wb.create_sheet("2-Produtos")
    ws2.freeze_panes = "A5"
    titulo_aba(ws2, "PRODUTOS",
        "Codigo: unico (ex: 47, P001).   Descricao: nome do produto.   "
        "O Codigo do Produto e referenciado nas abas de Cores/Estampas e Servicos.")
    ws2.merge_cells("A3:B3")
    cabec(ws2, 1, "CODIGO *", largura=14)
    cabec(ws2, 2, "DESCRICAO *", largura=40)
    rows2 = db.execute("SELECT codigo, descricao FROM produtos ORDER BY codigo").fetchall()
    for i, row in enumerate(rows2):
        ln = 5 + i
        ws2.cell(ln, 1, row["codigo"])
        ws2.cell(ln, 2, row["descricao"])
        preencher_verde(ws2, ln, 2)
    inicio2 = 5 + len(rows2)
    for ln in range(inicio2, inicio2 + NLINHAS):
        zebrar(ws2, ln, 2)

    # ── ABA 3: Cores / Estampas
    ws3 = wb.create_sheet("3-Cores_Estampas")
    ws3.freeze_panes = "A5"
    titulo_aba(ws3, "CORES / ESTAMPAS",
        "Codigo: unico (ex: C001).   Codigo do Produto: identico ao da aba 2-Produtos.   "
        "Descricao: nome da cor ou estampa.")
    ws3.merge_cells("A3:C3")
    cabec(ws3, 1, "CODIGO *", largura=14)
    cabec(ws3, 2, "CODIGO DO PRODUTO *", largura=22)
    cabec(ws3, 3, "DESCRICAO *", largura=36)
    rows3 = db.execute("""
        SELECT ce.codigo, p.codigo AS produto_codigo, ce.descricao
        FROM cores_estampas ce JOIN produtos p ON ce.produto_id = p.id
        ORDER BY p.codigo, ce.codigo
    """).fetchall()
    for i, row in enumerate(rows3):
        ln = 5 + i
        ws3.cell(ln, 1, row["codigo"])
        ws3.cell(ln, 2, row["produto_codigo"])
        ws3.cell(ln, 3, row["descricao"])
        preencher_verde(ws3, ln, 3)
    inicio3 = 5 + len(rows3)
    maior_ce = 0
    for r in rows3:
        m = re.search(r'(\d+)$', str(r["codigo"]))
        if m:
            maior_ce = max(maior_ce, int(m.group(1)))
    fonte_sug = Font(color="AAAAAA", italic=True, size=9)
    for i, ln in enumerate(range(inicio3, inicio3 + NLINHAS)):
        zebrar(ws3, ln, 3)
        c = ws3.cell(ln, 1, "CE-{:04d}".format(maior_ce + i + 1))
        c.font = fonte_sug
        c.alignment = Alignment(horizontal="center", vertical="center")

    # ── ABA 4: Serviços
    ws4 = wb.create_sheet("4-Servicos")
    ws4.freeze_panes = "A5"
    titulo_aba(ws4, "SERVICOS",
        "Codigo: unico.   Codigo do Produto: mesmo da aba 2-Produtos.   "
        "Descricao: nome do servico.   Valor Com Registro e Valor Sem Registro: use ponto decimal (ex: 2.50).")
    ws4.merge_cells("A3:E3")
    cabec(ws4, 1, "CODIGO *", largura=14)
    cabec(ws4, 2, "CODIGO DO PRODUTO *", largura=22)
    cabec(ws4, 3, "DESCRICAO *", largura=32)
    cabec(ws4, 4, "VALOR COM REGISTRO *", largura=20)
    cabec(ws4, 5, "VALOR SEM REGISTRO *", largura=20)
    rows4 = db.execute("""
        SELECT s.codigo, p.codigo AS produto_codigo, s.descricao, s.valor_com_registro, s.valor_sem_registro
        FROM servicos s JOIN produtos p ON s.produto_id = p.id
        ORDER BY p.codigo, s.codigo
    """).fetchall()
    for i, row in enumerate(rows4):
        ln = 5 + i
        ws4.cell(ln, 1, row["codigo"])
        ws4.cell(ln, 2, row["produto_codigo"])
        ws4.cell(ln, 3, row["descricao"])
        ws4.cell(ln, 4, row["valor_com_registro"]).number_format = '#,##0.00'
        ws4.cell(ln, 5, row["valor_sem_registro"]).number_format = '#,##0.00'
        preencher_verde(ws4, ln, 5)
    inicio4 = 5 + len(rows4)
    maior_s = 0
    for r in rows4:
        m = re.search(r'(\d+)$', str(r["codigo"]))
        if m:
            maior_s = max(maior_s, int(m.group(1)))
    fonte_sug4 = Font(color="AAAAAA", italic=True, size=9)
    for i, ln in enumerate(range(inicio4, inicio4 + NLINHAS)):
        zebrar(ws4, ln, 5)
        ws4.cell(ln, 4).number_format = '#,##0.00'
        ws4.cell(ln, 5).number_format = '#,##0.00'
        c = ws4.cell(ln, 1, "S-{:04d}".format(maior_s + i + 1))
        c.font = fonte_sug4
        c.alignment = Alignment(horizontal="center", vertical="center")

    # ── ABA LEIA-ME
    ws5 = wb.create_sheet("LEIA-ME")
    ws5.sheet_properties.tabColor = "E94560"
    ws5.column_dimensions["A"].width = 90
    linhas_readme = [
        (1, "INSTRUCOES DE PREENCHIMENTO - Casa Sanchez - Importacao em Massa", True, 14, COR_TITULO),
        (3, "ORDEM DE PREENCHIMENTO", True, 11, "1A1A2E"),
        (4, "  1. Comece pela aba 2-Produtos.", False, 10, None),
        (5, "  2. Depois 3-Cores_Estampas e 4-Servicos.", False, 10, None),
        (6, "  3. Por ultimo, 1-Prestadores.", False, 10, None),
        (8, "REGRAS GERAIS", True, 11, "1A1A2E"),
        (9, "  Campos com * sao OBRIGATORIOS.", False, 10, None),
        (10, "  Codigos devem ser unicos dentro de cada aba.", False, 10, None),
        (11, "  Nao altere a linha 4 (cabecalhos azuis).", False, 10, None),
        (12, "  Linhas em VERDE ja existem no banco — inclua novas abaixo delas.", False, 10, None),
        (13, "  O sistema ignora cadastros duplicados automaticamente.", False, 10, None),
    ]
    for ln, texto, bold, size, cor in linhas_readme:
        c = ws5.cell(row=ln, column=1, value=texto)
        c.font = Font(bold=bold, size=size, color=cor or "222222")
        c.alignment = Alignment(vertical="center", wrap_text=True)
        ws5.row_dimensions[ln].height = 22 if bold else 18
        if bold and cor == "1A1A2E":
            c.fill = PatternFill("solid", fgColor="E8EEFF")

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return send_file(buf, as_attachment=True,
                     download_name="importacao_cadastros.xlsx",
                     mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


@app.route("/aprendizado-sql")
def aprendizado_sql():
    return render_template("aprendizado_sql.html")


# ===========================================================================
# MÓDULO PEDIDOS DE VENDA
# ===========================================================================

def _proximo_numero_pedido(db):
    row = db.execute("SELECT MAX(numero) AS m FROM pedidos").fetchone()
    return (row["m"] or 0) + 1


def _recalcular_total_pedido(db, pedido_id):
    row = db.execute(
        "SELECT COALESCE(SUM(subtotal),0) AS t FROM itens_pedido WHERE pedido_id = ?",
        (pedido_id,)
    ).fetchone()
    db.execute("UPDATE pedidos SET total = ? WHERE id = ?", (row["t"], pedido_id))


# ── Dashboard Vendas ─────────────────────────────────────────────────────────

@app.route("/vendas/")
def vendas_dashboard():
    db = get_db()
    pedidos = db.execute("""
        SELECT p.id, p.numero, p.data, p.status, p.total,
               c.nome AS cliente_nome, c.codigo AS cliente_codigo,
               u.usuario AS vendedor_nome
        FROM pedidos p
        JOIN clientes c ON c.id = p.cliente_id
        JOIN usuarios u ON u.id = p.usuario_id
        ORDER BY p.id DESC LIMIT 50
    """).fetchall()
    totais = db.execute("""
        SELECT
            COUNT(*) AS total,
            SUM(CASE WHEN status='aberto' THEN 1 ELSE 0 END) AS abertos,
            COALESCE(SUM(CASE WHEN status='aberto' THEN total ELSE 0 END),0) AS valor_aberto
        FROM pedidos
    """).fetchone()
    return render_template("vendas/dashboard.html", pedidos=pedidos, totais=totais)


# ── Clientes ─────────────────────────────────────────────────────────────────

@app.route("/vendas/clientes/")
def vendas_clientes():
    db = get_db()
    q = request.args.get("q", "").strip()
    if q:
        clientes = db.execute(
            "SELECT * FROM clientes WHERE ativo=1 AND (nome LIKE ? OR codigo LIKE ?) ORDER BY nome",
            (f"%{q}%", f"%{q}%")
        ).fetchall()
    else:
        clientes = db.execute("SELECT * FROM clientes WHERE ativo=1 ORDER BY nome").fetchall()
    return render_template("vendas/clientes_lista.html", clientes=clientes, q=q)


@app.route("/vendas/clientes/importar", methods=["GET", "POST"])
def vendas_importar_clientes():
    if request.method == "POST":
        arquivo = request.files.get("arquivo")
        if not arquivo or not arquivo.filename.endswith((".xlsx", ".xls")):
            flash("Envie um arquivo Excel (.xlsx).", "erro")
            return redirect(request.url)
        import openpyxl
        wb = openpyxl.load_workbook(arquivo, data_only=True)
        ws = wb.active
        headers = [str(c.value or "").strip().lower() for c in next(ws.iter_rows(min_row=1, max_row=1))]
        db = get_db()
        importados = atualizados = erros = 0
        for row in ws.iter_rows(min_row=2, values_only=True):
            linha = {headers[i]: (str(v).strip() if v is not None else "") for i, v in enumerate(row) if i < len(headers)}
            codigo = linha.get("codigo") or linha.get("cód") or linha.get("cod") or linha.get("código")
            nome   = linha.get("nome") or linha.get("razao social") or linha.get("razão social") or linha.get("cliente")
            if not codigo or not nome:
                erros += 1
                continue
            dados = {
                "codigo": codigo, "nome": nome,
                "cpf_cnpj": linha.get("cpf_cnpj") or linha.get("cnpj") or linha.get("cpf") or "",
                "telefone": linha.get("telefone") or linha.get("fone") or "",
                "email":    linha.get("email") or "",
                "endereco": linha.get("endereco") or linha.get("endereço") or "",
                "cidade":   linha.get("cidade") or "",
                "estado":   linha.get("estado") or linha.get("uf") or "",
            }
            existente = db.execute("SELECT id FROM clientes WHERE codigo = ?", (codigo,)).fetchone()
            if existente:
                db.execute("""UPDATE clientes SET nome=?,cpf_cnpj=?,telefone=?,email=?,endereco=?,cidade=?,estado=?
                              WHERE codigo=?""",
                           (dados["nome"], dados["cpf_cnpj"], dados["telefone"], dados["email"],
                            dados["endereco"], dados["cidade"], dados["estado"], codigo))
                atualizados += 1
            else:
                db.execute("""INSERT INTO clientes (codigo,nome,cpf_cnpj,telefone,email,endereco,cidade,estado)
                              VALUES (:codigo,:nome,:cpf_cnpj,:telefone,:email,:endereco,:cidade,:estado)""", dados)
                importados += 1
        db.commit()
        flash(f"Importação concluída: {importados} inseridos, {atualizados} atualizados, {erros} ignorados (sem código ou nome).", "sucesso")
        return redirect(url_for("vendas_clientes"))
    return render_template("vendas/clientes_importar.html")


# ── Representantes ───────────────────────────────────────────────────────────

@app.route("/vendas/representantes/", methods=["GET", "POST"])
def vendas_representantes():
    db = get_db()
    if request.method == "POST":
        nome   = request.form.get("nome", "").strip()
        codigo = request.form.get("codigo", "").strip()
        tel    = request.form.get("telefone", "").strip()
        if not nome:
            flash("Informe o nome do representante.", "erro")
        else:
            db.execute("INSERT INTO representantes (nome,codigo,telefone) VALUES (?,?,?)", (nome, codigo, tel))
            db.commit()
            flash("Representante cadastrado.", "sucesso")
        return redirect(url_for("vendas_representantes"))
    reps = db.execute("SELECT * FROM representantes WHERE ativo=1 ORDER BY nome").fetchall()
    return render_template("vendas/representantes_lista.html", representantes=reps)


@app.route("/vendas/representantes/<int:rep_id>/editar", methods=["POST"])
def vendas_editar_representante(rep_id):
    db = get_db()
    nome   = request.form.get("nome", "").strip()
    codigo = request.form.get("codigo", "").strip()
    tel    = request.form.get("telefone", "").strip()
    if nome:
        db.execute("UPDATE representantes SET nome=?,codigo=?,telefone=? WHERE id=?", (nome, codigo, tel, rep_id))
        db.commit()
        flash("Representante atualizado.", "sucesso")
    return redirect(url_for("vendas_representantes"))


@app.route("/vendas/representantes/<int:rep_id>/excluir", methods=["POST"])
def vendas_excluir_representante(rep_id):
    db = get_db()
    em_uso = db.execute("SELECT COUNT(*) AS n FROM pedidos WHERE representante_id=?", (rep_id,)).fetchone()["n"]
    if em_uso:
        flash("Não é possível excluir: representante já usado em pedidos.", "erro")
    else:
        db.execute("DELETE FROM representantes WHERE id=?", (rep_id,))
        db.commit()
        flash("Representante excluído.", "sucesso")
    return redirect(url_for("vendas_representantes"))


# ── Tabelas de Preços ────────────────────────────────────────────────────────

@app.route("/vendas/tabelas/", methods=["GET", "POST"])
def vendas_tabelas():
    db = get_db()
    if request.method == "POST":
        nome = request.form.get("nome", "").strip()
        val  = request.form.get("validade_ate", "").strip() or None
        if not nome:
            flash("Informe o nome da tabela.", "erro")
        else:
            db.execute("INSERT INTO tabelas_precos (nome, validade_ate) VALUES (?,?)", (nome, val))
            db.commit()
            flash("Tabela criada.", "sucesso")
        return redirect(url_for("vendas_tabelas"))
    tabelas = db.execute("""
        SELECT t.*, COUNT(i.id) AS qtd_produtos
        FROM tabelas_precos t
        LEFT JOIN itens_tabela_precos i ON i.tabela_id = t.id
        GROUP BY t.id ORDER BY t.nome
    """).fetchall()
    return render_template("vendas/tabelas_lista.html", tabelas=tabelas)


@app.route("/vendas/tabelas/<int:tabela_id>/", methods=["GET", "POST"])
def vendas_tabela_detalhe(tabela_id):
    db = get_db()
    tabela = db.execute("SELECT * FROM tabelas_precos WHERE id=?", (tabela_id,)).fetchone()
    if not tabela:
        flash("Tabela não encontrada.", "erro")
        return redirect(url_for("vendas_tabelas"))
    if request.method == "POST":
        acao = request.form.get("acao")
        if acao == "add_item":
            produto_id = request.form.get("produto_id", type=int)
            preco      = request.form.get("preco_unitario", type=float)
            if produto_id and preco is not None:
                try:
                    db.execute("INSERT INTO itens_tabela_precos (tabela_id,produto_id,preco_unitario) VALUES (?,?,?)",
                               (tabela_id, produto_id, preco))
                    db.commit()
                except sqlite3.IntegrityError:
                    db.execute("UPDATE itens_tabela_precos SET preco_unitario=? WHERE tabela_id=? AND produto_id=?",
                               (preco, tabela_id, produto_id))
                    db.commit()
        elif acao == "excluir_item":
            item_id = request.form.get("item_id", type=int)
            if item_id:
                db.execute("DELETE FROM itens_tabela_precos WHERE id=? AND tabela_id=?", (item_id, tabela_id))
                db.commit()
        elif acao == "editar_tabela":
            nome = request.form.get("nome", "").strip()
            val  = request.form.get("validade_ate", "").strip() or None
            ativa = 1 if request.form.get("ativa") else 0
            if nome:
                db.execute("UPDATE tabelas_precos SET nome=?,validade_ate=?,ativa=? WHERE id=?",
                           (nome, val, ativa, tabela_id))
                db.commit()
                flash("Tabela atualizada.", "sucesso")
        return redirect(url_for("vendas_tabela_detalhe", tabela_id=tabela_id))
    itens = db.execute("""
        SELECT i.id, i.preco_unitario, p.id AS produto_id, p.codigo, p.descricao
        FROM itens_tabela_precos i
        JOIN produtos p ON p.id = i.produto_id
        WHERE i.tabela_id = ?
        ORDER BY p.descricao
    """, (tabela_id,)).fetchall()
    produtos_disponiveis = db.execute(
        "SELECT id, codigo, descricao FROM produtos ORDER BY descricao"
    ).fetchall()
    return render_template("vendas/tabela_detalhe.html", tabela=tabela, itens=itens,
                           produtos_disponiveis=produtos_disponiveis)


# ── Pedidos ───────────────────────────────────────────────────────────────────

@app.route("/vendas/pedidos/")
def vendas_pedidos():
    db = get_db()
    status = request.args.get("status", "")
    q = request.args.get("q", "").strip()
    sql = """
        SELECT p.id, p.numero, p.data, p.status, p.total,
               c.nome AS cliente_nome, c.codigo AS cliente_codigo,
               u.usuario AS vendedor_nome,
               r.nome AS representante_nome
        FROM pedidos p
        JOIN clientes c ON c.id = p.cliente_id
        JOIN usuarios u ON u.id = p.usuario_id
        LEFT JOIN representantes r ON r.id = p.representante_id
        WHERE 1=1
    """
    params = []
    if status:
        sql += " AND p.status = ?"
        params.append(status)
    if q:
        sql += " AND (c.nome LIKE ? OR c.codigo LIKE ? OR CAST(p.numero AS TEXT) LIKE ?)"
        params += [f"%{q}%", f"%{q}%", f"%{q}%"]
    sql += " ORDER BY p.id DESC"
    pedidos = db.execute(sql, params).fetchall()
    return render_template("vendas/pedidos_lista.html", pedidos=pedidos, status=status, q=q)


@app.route("/vendas/pedidos/novo", methods=["GET", "POST"])
def vendas_pedido_novo():
    db = get_db()
    if request.method == "POST":
        cliente_id      = request.form.get("cliente_id", type=int)
        representante_id = request.form.get("representante_id", type=int) or None
        tabela_id       = request.form.get("tabela_id", type=int) or None
        data            = request.form.get("data") or date.today().isoformat()
        obs             = request.form.get("observacao", "").strip()
        usuario_id      = session["usuario_id"]
        if not cliente_id:
            flash("Selecione um cliente.", "erro")
            return redirect(request.url)
        numero = _proximo_numero_pedido(db)
        cur = db.execute(
            """INSERT INTO pedidos (numero,data,cliente_id,usuario_id,representante_id,tabela_id,observacao)
               VALUES (?,?,?,?,?,?,?)""",
            (numero, data, cliente_id, usuario_id, representante_id, tabela_id, obs)
        )
        db.commit()
        return redirect(url_for("vendas_pedido_ver", pedido_id=cur.lastrowid))
    clientes     = db.execute("SELECT id, codigo, nome FROM clientes WHERE ativo=1 ORDER BY nome").fetchall()
    representantes = db.execute("SELECT id, nome FROM representantes WHERE ativo=1 ORDER BY nome").fetchall()
    tabelas      = db.execute("SELECT id, nome FROM tabelas_precos WHERE ativa=1 ORDER BY nome").fetchall()
    tabela_padrao = db.execute("SELECT id FROM tabelas_precos WHERE nome='Padrão Loja' LIMIT 1").fetchone()
    tabela_padrao_id = tabela_padrao["id"] if tabela_padrao else None
    return render_template("vendas/pedido_novo.html", clientes=clientes,
                           representantes=representantes, tabelas=tabelas,
                           tabela_padrao_id=tabela_padrao_id,
                           hoje=date.today().isoformat())


@app.route("/vendas/pedidos/<int:pedido_id>", methods=["GET", "POST"])
def vendas_pedido_ver(pedido_id):
    db = get_db()
    pedido = db.execute("""
        SELECT p.*, c.nome AS cliente_nome, c.codigo AS cliente_codigo,
               c.telefone AS cliente_tel, c.cidade AS cliente_cidade,
               u.usuario AS vendedor_nome,
               r.nome AS representante_nome,
               t.nome AS tabela_nome
        FROM pedidos p
        JOIN clientes c ON c.id = p.cliente_id
        JOIN usuarios u ON u.id = p.usuario_id
        LEFT JOIN representantes r ON r.id = p.representante_id
        LEFT JOIN tabelas_precos t ON t.id = p.tabela_id
        WHERE p.id = ?
    """, (pedido_id,)).fetchone()
    if not pedido:
        flash("Pedido não encontrado.", "erro")
        return redirect(url_for("vendas_pedidos"))

    if request.method == "POST":
        acao = request.form.get("acao")
        if acao == "add_item" and pedido["status"] == "aberto":
            produto_id      = request.form.get("produto_id", type=int)
            cor_estampa_id  = request.form.get("cor_estampa_id", type=int) or None
            cor_estampa_nome = request.form.get("cor_estampa_nome", "").strip() or None
            quantidade      = request.form.get("quantidade", type=int) or 1
            preco_unitario  = request.form.get("preco_unitario", type=float) or 0.0
            foto_base64     = request.form.get("foto_base64", "").strip() or None
            obs_item        = request.form.get("obs_item", "").strip() or None
            subtotal        = round(quantidade * preco_unitario, 2)
            # Busca nome da cor se foi passado o ID
            if cor_estampa_id and not cor_estampa_nome:
                c = db.execute("SELECT descricao FROM cores_estampas WHERE id=?", (cor_estampa_id,)).fetchone()
                if c:
                    cor_estampa_nome = c["descricao"]
            if produto_id:
                db.execute("""INSERT INTO itens_pedido
                              (pedido_id,produto_id,cor_estampa_id,cor_estampa_nome,quantidade,preco_unitario,subtotal,foto_base64,obs)
                              VALUES (?,?,?,?,?,?,?,?,?)""",
                           (pedido_id, produto_id, cor_estampa_id, cor_estampa_nome,
                            quantidade, preco_unitario, subtotal, foto_base64, obs_item))
                _recalcular_total_pedido(db, pedido_id)
                db.commit()
        elif acao == "excluir_item" and pedido["status"] == "aberto":
            item_id = request.form.get("item_id", type=int)
            if item_id:
                db.execute("DELETE FROM itens_pedido WHERE id=? AND pedido_id=?", (item_id, pedido_id))
                _recalcular_total_pedido(db, pedido_id)
                db.commit()
        elif acao == "salvar_pagamento" and pedido["status"] == "aberto":
            desconto     = request.form.get("desconto", type=float) or 0.0
            cond_pag     = request.form.get("cond_pagamento", "avista")
            parcelas     = request.form.get("parcelas", type=int) or 1
            if cond_pag not in ("avista", "prazo"):
                cond_pag = "avista"
            db.execute(
                "UPDATE pedidos SET desconto=?, cond_pagamento=?, parcelas=? WHERE id=?",
                (desconto, cond_pag, parcelas, pedido_id)
            )
            db.commit()
        elif acao == "confirmar":
            db.execute("UPDATE pedidos SET status='confirmado' WHERE id=?", (pedido_id,))
            db.commit()
            flash("Pedido confirmado.", "sucesso")
        elif acao == "cancelar":
            db.execute("UPDATE pedidos SET status='cancelado' WHERE id=?", (pedido_id,))
            db.commit()
            flash("Pedido cancelado.", "sucesso")
        elif acao == "reabrir":
            db.execute("UPDATE pedidos SET status='aberto' WHERE id=?", (pedido_id,))
            db.commit()
        return redirect(url_for("vendas_pedido_ver", pedido_id=pedido_id))

    itens = db.execute("""
        SELECT i.*, p.codigo AS produto_codigo, p.descricao AS produto_descricao
        FROM itens_pedido i
        JOIN produtos p ON p.id = i.produto_id
        WHERE i.pedido_id = ?
        ORDER BY i.id
    """, (pedido_id,)).fetchall()

    # Produtos para o formulário de adicionar item
    produtos = db.execute("SELECT id, codigo, descricao FROM produtos ORDER BY descricao").fetchall()
    # Se pedido tem tabela, carrega preços dela para sugestão
    precos_tabela = {}
    if pedido["tabela_id"]:
        rows = db.execute(
            "SELECT produto_id, preco_unitario FROM itens_tabela_precos WHERE tabela_id=?",
            (pedido["tabela_id"],)
        ).fetchall()
        precos_tabela = {r["produto_id"]: r["preco_unitario"] for r in rows}

    return render_template("vendas/pedido_ver.html", pedido=pedido, itens=itens,
                           produtos=produtos, precos_tabela=precos_tabela)


# ===========================================================================
# MÓDULO PEDIDOS DE VENDA — MOBILE (/m/vendas/)
# ===========================================================================

@app.route("/m/vendas/")
def m_vendas_dashboard():
    db = get_db()
    pedidos = db.execute("""
        SELECT p.id, p.numero, p.data, p.status, p.total, c.nome AS cliente_nome
        FROM pedidos p
        JOIN clientes c ON c.id = p.cliente_id
        WHERE p.usuario_id = ?
        ORDER BY p.id DESC LIMIT 30
    """, (session["usuario_id"],)).fetchall()
    return render_template("mobile/vendas/dashboard.html", pedidos=pedidos)


@app.route("/m/vendas/pedidos/")
def m_vendas_pedidos():
    db = get_db()
    pedidos = db.execute("""
        SELECT p.id, p.numero, p.data, p.status, p.total,
               c.nome AS cliente_nome
        FROM pedidos p
        JOIN clientes c ON c.id = p.cliente_id
        ORDER BY p.id DESC
    """).fetchall()
    return render_template("mobile/vendas/pedidos_lista.html", pedidos=pedidos)


@app.route("/m/vendas/pedidos/novo", methods=["GET", "POST"])
def m_vendas_pedido_novo():
    db = get_db()
    if request.method == "POST":
        cliente_id       = request.form.get("cliente_id", type=int)
        representante_id = request.form.get("representante_id", type=int) or None
        tabela_id        = request.form.get("tabela_id", type=int) or None
        data             = request.form.get("data") or date.today().isoformat()
        obs              = request.form.get("observacao", "").strip()
        usuario_id       = session["usuario_id"]
        if not cliente_id:
            flash("Selecione um cliente.", "erro")
            return redirect(request.url)
        numero = _proximo_numero_pedido(db)
        cur = db.execute(
            """INSERT INTO pedidos (numero,data,cliente_id,usuario_id,representante_id,tabela_id,observacao)
               VALUES (?,?,?,?,?,?,?)""",
            (numero, data, cliente_id, usuario_id, representante_id, tabela_id, obs),
        )
        db.commit()
        return redirect(url_for("m_vendas_pedido_ver", pedido_id=cur.lastrowid))
    clientes       = db.execute("SELECT id, codigo, nome FROM clientes WHERE ativo=1 ORDER BY nome").fetchall()
    representantes = db.execute("SELECT id, nome FROM representantes WHERE ativo=1 ORDER BY nome").fetchall()
    tabelas        = db.execute("SELECT id, nome FROM tabelas_precos WHERE ativa=1 ORDER BY nome").fetchall()
    tabela_padrao  = db.execute("SELECT id FROM tabelas_precos WHERE nome='Padrão Loja' LIMIT 1").fetchone()
    tabela_padrao_id = tabela_padrao["id"] if tabela_padrao else None
    return render_template("mobile/vendas/pedido_novo.html",
                           clientes=clientes, representantes=representantes,
                           tabelas=tabelas, tabela_padrao_id=tabela_padrao_id,
                           hoje=date.today().isoformat())


@app.route("/m/vendas/pedidos/<int:pedido_id>", methods=["GET", "POST"])
def m_vendas_pedido_ver(pedido_id):
    db = get_db()
    pedido = db.execute("""
        SELECT p.*, c.nome AS cliente_nome, c.codigo AS cliente_codigo,
               u.usuario AS vendedor_nome,
               r.nome AS representante_nome,
               t.nome AS tabela_nome
        FROM pedidos p
        JOIN clientes c ON c.id = p.cliente_id
        JOIN usuarios u ON u.id = p.usuario_id
        LEFT JOIN representantes r ON r.id = p.representante_id
        LEFT JOIN tabelas_precos t ON t.id = p.tabela_id
        WHERE p.id = ?
    """, (pedido_id,)).fetchone()
    if not pedido:
        return redirect(url_for("m_vendas_dashboard"))

    if request.method == "POST":
        acao = request.form.get("acao")
        if acao == "add_item" and pedido["status"] == "aberto":
            produto_id       = request.form.get("produto_id", type=int)
            cor_estampa_id   = request.form.get("cor_estampa_id", type=int) or None
            cor_estampa_nome = request.form.get("cor_estampa_nome", "").strip() or None
            quantidade       = request.form.get("quantidade", type=int) or 1
            preco_unitario   = request.form.get("preco_unitario", type=float) or 0.0
            foto_base64      = request.form.get("foto_base64", "").strip() or None
            obs_item         = request.form.get("obs_item", "").strip() or None
            subtotal         = round(quantidade * preco_unitario, 2)
            if cor_estampa_id and not cor_estampa_nome:
                c = db.execute("SELECT descricao FROM cores_estampas WHERE id=?", (cor_estampa_id,)).fetchone()
                if c:
                    cor_estampa_nome = c["descricao"]
            if produto_id:
                db.execute("""INSERT INTO itens_pedido
                    (pedido_id,produto_id,cor_estampa_id,cor_estampa_nome,quantidade,preco_unitario,subtotal,foto_base64,obs)
                    VALUES (?,?,?,?,?,?,?,?,?)""",
                    (pedido_id, produto_id, cor_estampa_id, cor_estampa_nome,
                     quantidade, preco_unitario, subtotal, foto_base64, obs_item))
                _recalcular_total_pedido(db, pedido_id)
                db.commit()
        elif acao == "excluir_item" and pedido["status"] == "aberto":
            item_id = request.form.get("item_id", type=int)
            if item_id:
                db.execute("DELETE FROM itens_pedido WHERE id=? AND pedido_id=?", (item_id, pedido_id))
                _recalcular_total_pedido(db, pedido_id)
                db.commit()
        elif acao == "confirmar":
            db.execute("UPDATE pedidos SET status='confirmado' WHERE id=?", (pedido_id,))
            db.commit()
        elif acao == "cancelar":
            db.execute("UPDATE pedidos SET status='cancelado' WHERE id=?", (pedido_id,))
            db.commit()
        elif acao == "salvar_pagamento" and pedido["status"] == "aberto":
            desconto     = request.form.get("desconto", type=float) or 0.0
            cond_pag     = request.form.get("cond_pagamento", "avista")
            parcelas     = request.form.get("parcelas", type=int) or 1
            if cond_pag not in ("avista", "prazo"):
                cond_pag = "avista"
            db.execute(
                "UPDATE pedidos SET desconto=?, cond_pagamento=?, parcelas=? WHERE id=?",
                (desconto, cond_pag, parcelas, pedido_id)
            )
            db.commit()
        elif acao == "reabrir":
            db.execute("UPDATE pedidos SET status='aberto' WHERE id=?", (pedido_id,))
            db.commit()
        return redirect(url_for("m_vendas_pedido_ver", pedido_id=pedido_id))

    itens = db.execute("""
        SELECT i.*, p.codigo AS produto_codigo, p.descricao AS produto_descricao
        FROM itens_pedido i
        JOIN produtos p ON p.id = i.produto_id
        WHERE i.pedido_id = ?
        ORDER BY i.id
    """, (pedido_id,)).fetchall()

    produtos = db.execute("SELECT id, codigo, descricao FROM produtos ORDER BY descricao").fetchall()
    precos_tabela = {}
    if pedido["tabela_id"]:
        rows = db.execute(
            "SELECT produto_id, preco_unitario FROM itens_tabela_precos WHERE tabela_id=?",
            (pedido["tabela_id"],)
        ).fetchall()
        precos_tabela = {r["produto_id"]: r["preco_unitario"] for r in rows}

    return render_template("mobile/vendas/pedido_ver.html",
                           pedido=pedido, itens=itens,
                           produtos=produtos, precos_tabela=precos_tabela)


# API: retorna cores/estampas de um produto (usado no JS do pedido)
@app.route("/api/produto/<int:produto_id>/cores")
def api_produto_cores(produto_id):
    db = get_db()
    cores = db.execute(
        "SELECT id, codigo, descricao FROM cores_estampas WHERE produto_id=? ORDER BY descricao",
        (produto_id,)
    ).fetchall()
    return {"cores": [dict(c) for c in cores]}


# ---------------------------------------------------------------------------
# Módulo Etiquetas de Gôndola
# ---------------------------------------------------------------------------

@app.route("/etiquetas/")
def etiquetas_index():
    if not tem_permissao("etiquetas"):
        flash("Acesso negado.", "erro")
        return redirect(url_for("login"))
    db = get_db()
    db.execute(
        "UPDATE etiquetas_produtos SET preco_promocao=NULL, promo_validade=NULL "
        "WHERE promo_validade IS NOT NULL AND promo_validade < date('now')"
    )
    db.commit()
    produtos = db.execute(
        "SELECT * FROM etiquetas_produtos ORDER BY descricao"
    ).fetchall()
    total = len(produtos)
    hoje = date.today().isoformat()
    return render_template("etiquetas/index.html", produtos=produtos, total=total, hoje=hoje)


@app.route("/etiquetas/nome-generico", methods=["POST"])
def etiquetas_nome_generico():
    if not tem_permissao("etiquetas"):
        return {"ok": False, "erro": "Acesso negado"}, 403
    db = get_db()
    pid  = request.form.get("id")
    nome = request.form.get("nome_generico", "").strip() or None
    db.execute("UPDATE etiquetas_produtos SET nome_generico=? WHERE id=?", (nome, pid))
    db.commit()
    return {"ok": True, "nome_generico": nome}


@app.route("/etiquetas/preco-promocao", methods=["POST"])
def etiquetas_preco_promocao():
    if not tem_permissao("etiquetas"):
        return {"ok": False, "erro": "Acesso negado"}, 403
    db = get_db()
    pid      = request.form.get("id")
    valor    = request.form.get("preco_promocao", "").strip().replace(",", ".")
    preco    = float(valor) if valor else None
    validade = request.form.get("promo_validade", "").strip() or None
    db.execute(
        "UPDATE etiquetas_produtos SET preco_promocao=?, promo_validade=? WHERE id=?",
        (preco, validade, pid)
    )
    db.commit()
    return {"ok": True, "preco_promocao": preco, "promo_validade": validade}


@app.route("/etiquetas/imprimir", methods=["POST"])
def etiquetas_imprimir():
    if not tem_permissao("etiquetas"):
        flash("Acesso negado.", "erro")
        return redirect(url_for("login"))
    ids = request.form.getlist("selecionados")
    layout = request.form.get("layout", "media")
    if not ids:
        flash("Selecione ao menos um produto.", "erro")
        return redirect(url_for("etiquetas_index"))
    db = get_db()
    placeholders = ",".join("?" * len(ids))
    produtos = db.execute(
        f"SELECT * FROM etiquetas_produtos WHERE id IN ({placeholders}) ORDER BY descricao",
        ids,
    ).fetchall()
    today = date.today().isoformat()
    return render_template("etiquetas/imprimir.html", produtos=produtos, layout=layout, today=today)


def _ler_tabela_handsys(arquivo):
    """Lê o relatório 'Tabela de Preços' exportado do Handsys (.xls ou .xlsx).

    O relatório vem paginado: cabeçalho da loja e a linha CÓDIGO/DESCRIÇÃO/A VISTA
    se repetem a cada página. Considera produto toda linha cujo código (coluna
    da palavra CÓDIGO) é só dígitos e cujo preço é numérico.
    Retorna (nome_da_tabela, [(codigo, descricao, preco), ...]).
    """
    import io
    nome = arquivo.filename.lower()
    conteudo = arquivo.read()
    if nome.endswith(".xls"):
        try:
            import xlrd
        except ImportError:
            raise ValueError("o servidor não tem a biblioteca 'xlrd' para ler .xls (veja instruções de instalação)")
        sh = xlrd.open_workbook(file_contents=conteudo).sheet_by_index(0)
        linhas = [[c.value for c in sh.row(r)] for r in range(sh.nrows)]
    elif nome.endswith(".xlsx"):
        import openpyxl
        ws = openpyxl.load_workbook(io.BytesIO(conteudo), data_only=True).active
        linhas = [list(r) for r in ws.iter_rows(values_only=True)]
    else:
        raise ValueError(f"'{arquivo.filename}' não é Excel (.xls ou .xlsx)")

    nome_tabela = ""
    col_cod = col_desc = col_preco = None
    produtos = {}
    for row in linhas:
        textos = [str(v).strip() if v is not None else "" for v in row]
        # Nome da tabela: célula seguinte a "Tabela de Preço:"
        for i, t in enumerate(textos):
            if t.lower().startswith("tabela de pre") and t.endswith(":"):
                nome_tabela = next((x for x in textos[i + 1:] if x), nome_tabela)
        # Linha de cabeçalho das colunas
        if any("DIGO" in t.upper() for t in textos) and any("DESCRI" in t.upper() for t in textos):
            col_cod = next(i for i, t in enumerate(textos) if "DIGO" in t.upper())
            col_desc = next(i for i, t in enumerate(textos) if "DESCRI" in t.upper())
            col_preco = next((i for i, t in enumerate(textos) if i > col_desc and t), None)
            continue
        if col_cod is None or col_preco is None or col_preco >= len(row):
            continue
        cod = row[col_cod]
        if isinstance(cod, float) and cod.is_integer():
            cod = int(cod)
        cod = str(cod).strip() if cod is not None else ""
        preco = row[col_preco]
        if not cod.isdigit() or isinstance(preco, bool) or not isinstance(preco, (int, float)):
            continue
        desc = " ".join(str(row[col_desc] or "").split())
        produtos[cod] = (cod, desc, round(float(preco), 2))
    return nome_tabela, list(produtos.values())


@app.route("/etiquetas/importar", methods=["GET", "POST"])
def etiquetas_importar():
    if not tem_permissao("etiquetas") and not tem_permissao("gerenciar_usuarios"):
        flash("Acesso negado.", "erro")
        return redirect(url_for("login"))
    db = get_db()
    if request.method == "POST":
        envios = [
            ("varejo", "preco_varejo", request.files.get("arquivo_varejo")),
            ("atacado", "preco_atacado", request.files.get("arquivo_atacado")),
        ]
        envios = [e for e in envios if e[2] and e[2].filename]
        if not envios:
            flash("Selecione ao menos um arquivo (Varejo e/ou Atacado).", "erro")
            return redirect(url_for("etiquetas_importar"))
        hoje = date.today().isoformat()
        resumo = []
        try:
            lidos = []
            for tipo, col, arq in envios:
                nome_tabela, produtos = _ler_tabela_handsys(arq)
                outro = "atacado" if tipo == "varejo" else "varejo"
                if outro in nome_tabela.lower() and tipo not in nome_tabela.lower():
                    raise ValueError(
                        f"o arquivo '{arq.filename}' é a tabela '{nome_tabela}', mas foi colocado no campo {tipo.upper()}"
                    )
                if not produtos:
                    raise ValueError(f"nenhum produto encontrado em '{arq.filename}'")
                lidos.append((tipo, col, produtos))
            # Carrega lista de bloqueados uma vez para não fazer 1 query por produto
            bloqueados = {r[0] for r in db.execute("SELECT codigo FROM etiquetas_codigos_bloqueados").fetchall()}
            # Só grava depois de ler todos os arquivos sem erro
            for tipo, col, produtos in lidos:
                inseridos = atualizados = ignorados = 0
                for cod, desc, preco in produtos:
                    if cod in bloqueados:
                        ignorados += 1
                        continue
                    existe = db.execute("SELECT id FROM etiquetas_produtos WHERE codigo=?", (cod,)).fetchone()
                    if existe:
                        db.execute(
                            f"UPDATE etiquetas_produtos SET {col}=?, descricao=?, atualizado_em=? WHERE codigo=?",
                            (preco, desc, hoje, cod),
                        )
                        atualizados += 1
                    else:
                        db.execute(
                            f"INSERT INTO etiquetas_produtos (codigo, descricao, {col}, atualizado_em) VALUES (?,?,?,?)",
                            (cod, desc, preco, hoje),
                        )
                        inseridos += 1
                msg = f"{tipo.capitalize()}: {atualizados} atualizados, {inseridos} novos"
                if ignorados:
                    msg += f", {ignorados} ignorados (bloqueados)"
                resumo.append(msg)
            db.commit()
            flash("Importação concluída — " + " | ".join(resumo) + ".", "sucesso")
        except Exception as e:
            db.rollback()
            flash(f"Erro na importação: {e}. Nada foi alterado.", "erro")
            return redirect(url_for("etiquetas_importar"))
        return redirect(url_for("etiquetas_index"))
    total = db.execute("SELECT COUNT(*) FROM etiquetas_produtos").fetchone()[0]
    ultima = db.execute("SELECT MAX(atualizado_em) FROM etiquetas_produtos").fetchone()[0]
    return render_template("etiquetas/importar.html", total=total, ultima=ultima)



if __name__ == "__main__":
    init_db()
    app.run(debug=True, port=5000)
