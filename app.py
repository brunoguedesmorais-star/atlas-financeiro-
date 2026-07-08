import os, json
from datetime import datetime, date, timedelta
from flask import Flask, jsonify, request, render_template, g, send_from_directory

app = Flask(__name__)

# ─── DETECÇÃO DE BANCO ────────────────────────────────────────────────────────
# DATABASE_URL = Railway/produção (PostgreSQL)
# Sem DATABASE_URL = local (SQLite)
DATABASE_URL = os.environ.get("DATABASE_URL", "")
USE_POSTGRES = bool(DATABASE_URL)

if USE_POSTGRES:
    import psycopg2
    import psycopg2.extras
    # Railway às vezes usa "postgres://" mas psycopg2 precisa de "postgresql://"
    if DATABASE_URL.startswith("postgres://"):
        DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql://", 1)
else:
    import sqlite3
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))
    DB_PATH = os.path.join(BASE_DIR, "atlas.db")

# ─── CONEXÃO ─────────────────────────────────────────────────────────────────
def get_db():
    if "db" not in g:
        if USE_POSTGRES:
            g.db = psycopg2.connect(DATABASE_URL, cursor_factory=psycopg2.extras.RealDictCursor)
        else:
            g.db = sqlite3.connect(DB_PATH)
            g.db.row_factory = sqlite3.Row
    return g.db

@app.teardown_appcontext
def close_db(e=None):
    db = g.pop("db", None)
    if db:
        db.close()

# ─── HELPER SQL ───────────────────────────────────────────────────────────────
# SQLite usa ? como placeholder, PostgreSQL usa %s
def ph(n=1):
    """Retorna placeholders corretos: (?,?,?) ou (%s,%s,%s)"""
    mark = "%s" if USE_POSTGRES else "?"
    return "(" + ",".join([mark]*n) + ")"

def q(sql):
    """Converte SQL SQLite para PostgreSQL se necessário"""
    if not USE_POSTGRES:
        return sql
    return (sql
        .replace("INTEGER PRIMARY KEY AUTOINCREMENT", "SERIAL PRIMARY KEY")
        .replace("?", "%s")
        .replace("INSERT OR IGNORE INTO", "INSERT INTO")
        .replace("INSERT OR REPLACE INTO", "INSERT INTO")
    )

def ex(db, sql, params=()):
    """Executa query e retorna cursor"""
    cur = db.cursor()
    cur.execute(q(sql), params)
    return cur

def fetchone(db, sql, params=()):
    cur = ex(db, sql, params)
    row = cur.fetchone()
    return dict(row) if row else None

def fetchall(db, sql, params=()):
    cur = ex(db, sql, params)
    return [dict(r) for r in cur.fetchall()]

def run(db, sql, params=()):
    """Executa sem retorno (INSERT/UPDATE/DELETE)"""
    ex(db, sql, params)

def runscript(db, sql):
    """Executa múltiplos statements (CREATE TABLE etc.)"""
    if USE_POSTGRES:
        cur = db.cursor()
        cur.execute(sql)
    else:
        db.executescript(sql)

# ─── INIT DB ─────────────────────────────────────────────────────────────────
def init_db():
    if USE_POSTGRES:
        conn = psycopg2.connect(DATABASE_URL, cursor_factory=psycopg2.extras.RealDictCursor)
    else:
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row

    cur = conn.cursor()

    # Criação das tabelas
    stmts = [
        """CREATE TABLE IF NOT EXISTS config (
            chave TEXT PRIMARY KEY, valor TEXT)""",
        """CREATE TABLE IF NOT EXISTS contas (
            id SERIAL PRIMARY KEY, nome TEXT NOT NULL, tipo TEXT,
            saldo_inicial REAL DEFAULT 0, cor TEXT DEFAULT '#3b82f6', ativa INTEGER DEFAULT 1)""" if USE_POSTGRES else
        """CREATE TABLE IF NOT EXISTS contas (
            id INTEGER PRIMARY KEY AUTOINCREMENT, nome TEXT NOT NULL, tipo TEXT,
            saldo_inicial REAL DEFAULT 0, cor TEXT DEFAULT '#3b82f6', ativa INTEGER DEFAULT 1)""",
        """CREATE TABLE IF NOT EXISTS lancamentos (
            id SERIAL PRIMARY KEY, data TEXT NOT NULL, descricao TEXT,
            categoria TEXT, conta TEXT, tipo TEXT,
            entrada REAL DEFAULT 0, saida REAL DEFAULT 0,
            observacao TEXT, criado_em TEXT)""" if USE_POSTGRES else
        """CREATE TABLE IF NOT EXISTS lancamentos (
            id INTEGER PRIMARY KEY AUTOINCREMENT, data TEXT NOT NULL, descricao TEXT,
            categoria TEXT, conta TEXT, tipo TEXT,
            entrada REAL DEFAULT 0, saida REAL DEFAULT 0,
            observacao TEXT, criado_em TEXT)""",
        """CREATE TABLE IF NOT EXISTS agenda (
            id SERIAL PRIMARY KEY, descricao TEXT NOT NULL, tipo TEXT,
            categoria TEXT, vencimento TEXT, valor REAL DEFAULT 0,
            status TEXT DEFAULT 'Pendente', pago_em TEXT,
            observacao TEXT, recorrente INTEGER DEFAULT 0, criado_em TEXT)""" if USE_POSTGRES else
        """CREATE TABLE IF NOT EXISTS agenda (
            id INTEGER PRIMARY KEY AUTOINCREMENT, descricao TEXT NOT NULL, tipo TEXT,
            categoria TEXT, vencimento TEXT, valor REAL DEFAULT 0,
            status TEXT DEFAULT 'Pendente', pago_em TEXT,
            observacao TEXT, recorrente INTEGER DEFAULT 0, criado_em TEXT)""",
        """CREATE TABLE IF NOT EXISTS dividas (
            id SERIAL PRIMARY KEY, credor TEXT NOT NULL, tipo TEXT,
            valor_original REAL, oferta_atual REAL,
            status TEXT DEFAULT 'Aberta', prioridade TEXT DEFAULT 'Alta',
            observacao TEXT, cor TEXT DEFAULT '#ef4444')""" if USE_POSTGRES else
        """CREATE TABLE IF NOT EXISTS dividas (
            id INTEGER PRIMARY KEY AUTOINCREMENT, credor TEXT NOT NULL, tipo TEXT,
            valor_original REAL, oferta_atual REAL,
            status TEXT DEFAULT 'Aberta', prioridade TEXT DEFAULT 'Alta',
            observacao TEXT, cor TEXT DEFAULT '#ef4444')""",
        """CREATE TABLE IF NOT EXISTS divida_pagamentos (
            id SERIAL PRIMARY KEY, divida_id INTEGER, valor REAL,
            data TEXT, observacao TEXT)""" if USE_POSTGRES else
        """CREATE TABLE IF NOT EXISTS divida_pagamentos (
            id INTEGER PRIMARY KEY AUTOINCREMENT, divida_id INTEGER, valor REAL,
            data TEXT, observacao TEXT)""",
        """CREATE TABLE IF NOT EXISTS metas (
            id SERIAL PRIMARY KEY, nome TEXT NOT NULL,
            valor_alvo REAL, valor_atual REAL DEFAULT 0,
            prazo TEXT, status TEXT DEFAULT 'Em andamento',
            cor TEXT DEFAULT '#10b981', observacao TEXT)""" if USE_POSTGRES else
        """CREATE TABLE IF NOT EXISTS metas (
            id INTEGER PRIMARY KEY AUTOINCREMENT, nome TEXT NOT NULL,
            valor_alvo REAL, valor_atual REAL DEFAULT 0,
            prazo TEXT, status TEXT DEFAULT 'Em andamento',
            cor TEXT DEFAULT '#10b981', observacao TEXT)""",
        """CREATE TABLE IF NOT EXISTS historico (
            id SERIAL PRIMARY KEY, mes TEXT UNIQUE,
            entradas REAL DEFAULT 0, saidas REAL DEFAULT 0,
            guardado REAL DEFAULT 0, gastos_desnecessarios REAL DEFAULT 0,
            dividas_pagas REAL DEFAULT 0, score INTEGER DEFAULT 0,
            observacao TEXT)""" if USE_POSTGRES else
        """CREATE TABLE IF NOT EXISTS historico (
            id INTEGER PRIMARY KEY AUTOINCREMENT, mes TEXT UNIQUE,
            entradas REAL DEFAULT 0, saidas REAL DEFAULT 0,
            guardado REAL DEFAULT 0, gastos_desnecessarios REAL DEFAULT 0,
            dividas_pagas REAL DEFAULT 0, score INTEGER DEFAULT 0,
            observacao TEXT)""",
    ]
    for stmt in stmts:
        cur.execute(stmt)
    conn.commit()

    # Seed apenas se vazio
    cur.execute("SELECT COUNT(*) as c FROM config")
    row = cur.fetchone()
    count = row["c"] if USE_POSTGRES else row[0]

    if count == 0:
        p = "%s" if USE_POSTGRES else "?"
        upsert_cfg = f"INSERT INTO config VALUES ({p},{p}) ON CONFLICT (chave) DO NOTHING" if USE_POSTGRES else f"INSERT OR IGNORE INTO config VALUES ({p},{p})"

        for k, v in [("nome_usuario","Bruno"),("saldo_santander","0"),
                     ("missao_mes","Reduzir iFood e besteiras"),("missao_limite","250")]:
            cur.execute(upsert_cfg, (k, v))

        hoje = date.today()
        mes = hoje.strftime("%Y-%m")
        agenda_items = [
            ("Parcela Will","Dívida","Dívidas",f"{mes}-05",1005.00,1),
            ("Comgás","Fixa","Contas da Casa",f"{mes}-05",12.40,1),
            ("Academia","Assinatura","Saúde",f"{mes}-10",200.00,1),
            ("Enel","Fixa","Contas da Casa",f"{mes}-20",271.98,1),
            ("Aluguel","Fixa","Moradia",f"{mes}-25",1500.00,1),
            ("Condomínio","Fixa","Moradia",f"{mes}-25",710.00,1),
            ("IPTU","Fixa","Moradia",f"{mes}-25",121.92,1),
            ("Vivo","Assinatura","Assinaturas",f"{mes}-25",100.00,1),
            ("Recarga celular","Avulsa","Assinaturas",f"{mes}-25",60.00,0),
            ("Seguro Suhai Moto","Fixa","Moto",f"{mes}-28",0.00,1),
        ]
        for item in agenda_items:
            cur.execute(
                f"INSERT INTO agenda (descricao,tipo,categoria,vencimento,valor,recorrente,criado_em) VALUES ({p},{p},{p},{p},{p},{p},{p})",
                (*item, datetime.now().isoformat()))

        dividas = [
            ("Itaú","3 dívidas agrupadas",63563.47,3928.83,"Aberta","Alta",""),
            ("Nubank","CPF",9485.96,853.74,"Aberta","Alta",""),
            ("Nubank","CPF",9962.51,939.78,"Aberta","Alta",""),
            ("Nubank","Grupo de dívidas CPF",47478.79,6020.46,"Aberta","Média",""),
            ("Nubank","CPF",28133.03,3628.80,"Aberta","Média",""),
            ("Mercado Pago","CPF",37494.60,1874.73,"Aberta","Alta","Prioridade: quitar primeiro"),
        ]
        for d in dividas:
            cur.execute(f"INSERT INTO dividas (credor,tipo,valor_original,oferta_atual,status,prioridade,observacao) VALUES ({p},{p},{p},{p},{p},{p},{p})", d)

        for m in [
            ("Reserva de emergência",5000.00,0,"Em andamento","#10b981",""),
            ("Quitar Dívidas CPF (Serasa)",17246.34,0,"Em andamento","#ef4444","Atualiza automaticamente"),
        ]:
            cur.execute(f"INSERT INTO metas (nome,valor_alvo,valor_atual,status,cor,observacao) VALUES ({p},{p},{p},{p},{p},{p})", m)

        cur.execute(f"INSERT INTO lancamentos (data,descricao,categoria,conta,tipo,entrada,saida,criado_em) VALUES ({p},{p},{p},{p},{p},{p},{p},{p})",
            (hoje.isoformat(),"Retirada da empresa","Receitas","Santander","Entrada",8000,0,datetime.now().isoformat()))
        cur.execute(f"INSERT INTO lancamentos (data,descricao,categoria,conta,tipo,entrada,saida,criado_em) VALUES ({p},{p},{p},{p},{p},{p},{p},{p})",
            (hoje.isoformat(),"Aluguel","Moradia","Santander","Saída",0,1500,datetime.now().isoformat()))

    conn.commit()
    conn.close()

def get_mes_atual():
    return date.today().strftime("%Y-%m")

def calcular_resumo(db, mes=None):
    if not mes: mes = get_mes_atual()
    cfg_rows = fetchall(db, "SELECT chave, valor FROM config")
    cfg = {r["chave"]: r["valor"] for r in cfg_rows}
    saldo_ini = float(cfg.get("saldo_santander", 0))
    like = mes + "%"
    entradas = fetchone(db, "SELECT COALESCE(SUM(entrada),0) as s FROM lancamentos WHERE data LIKE %s" if USE_POSTGRES else "SELECT COALESCE(SUM(entrada),0) as s FROM lancamentos WHERE data LIKE ?", (like,))["s"] or 0
    saidas = fetchone(db, "SELECT COALESCE(SUM(saida),0) as s FROM lancamentos WHERE data LIKE %s" if USE_POSTGRES else "SELECT COALESCE(SUM(saida),0) as s FROM lancamentos WHERE data LIKE ?", (like,))["s"] or 0
    comprometido = fetchone(db, "SELECT COALESCE(SUM(valor),0) as s FROM agenda WHERE vencimento LIKE %s AND status='Pendente'" if USE_POSTGRES else "SELECT COALESCE(SUM(valor),0) as s FROM agenda WHERE vencimento LIKE ? AND status='Pendente'", (like,))["s"] or 0
    total_fixos = fetchone(db, "SELECT COALESCE(SUM(valor),0) as s FROM agenda WHERE vencimento LIKE %s AND tipo IN ('Fixa','Assinatura')" if USE_POSTGRES else "SELECT COALESCE(SUM(valor),0) as s FROM agenda WHERE vencimento LIKE ? AND tipo IN ('Fixa','Assinatura')", (like,))["s"] or 0
    guardado = entradas - saidas
    dinheiro_livre = saldo_ini + entradas - saidas
    dinheiro_real = dinheiro_livre - comprometido
    return {"saldo_santander": saldo_ini, "entradas": entradas, "saidas": saidas,
            "guardado": guardado, "dinheiro_livre": dinheiro_livre,
            "comprometido": comprometido, "dinheiro_real": dinheiro_real, "total_fixos": total_fixos}

# ─── ROUTES ──────────────────────────────────────────────────────────────────
@app.route("/")
def index(): return render_template("index.html")

@app.route("/manifest.json")
def manifest():
    return send_from_directory("static", "manifest.json",
        mimetype="application/manifest+json")

@app.route("/service-worker.js")
def service_worker():
    return send_from_directory("static", "service-worker.js",
        mimetype="application/javascript")

@app.route("/api/dashboard")
def api_dashboard():
    db = get_db()
    mes = get_mes_atual()
    hoje_str = date.today().isoformat()
    em7 = (date.today()+timedelta(days=7)).isoformat()
    like = mes + "%"
    cfg_rows = fetchall(db, "SELECT chave, valor FROM config")
    cfg = {r["chave"]: r["valor"] for r in cfg_rows}
    resumo = calcular_resumo(db, mes)
    p = "%s" if USE_POSTGRES else "?"
    pendentes = fetchall(db, f"SELECT * FROM agenda WHERE status='Pendente' ORDER BY vencimento")
    atrasadas = [x for x in pendentes if x["vencimento"] and x["vencimento"] < hoje_str]
    proximas7 = [x for x in pendentes if x["vencimento"] and hoje_str <= x["vencimento"] <= em7]
    proxima = pendentes[0] if pendentes else None
    dividas = fetchall(db, "SELECT * FROM dividas WHERE status='Aberta'")
    total_dividas = sum(d["oferta_atual"] or 0 for d in dividas)
    por_cat = fetchall(db, f"SELECT categoria, SUM(saida) as total FROM lancamentos WHERE data LIKE {p} AND saida>0 GROUP BY categoria ORDER BY total DESC", (like,))
    extras_cats = ["iFood e Besteiras","iFood","Lazer","Besteiras","Gastos Desnecessários","Compras Pessoais"]
    gastos_extras = []
    for cat in extras_cats:
        r = fetchone(db, f"SELECT COALESCE(SUM(saida),0) as s FROM lancamentos WHERE data LIKE {p} AND categoria={p}", (like, cat))
        if r and (r["s"] or 0) > 0:
            gastos_extras.append({"categoria": cat, "valor": r["s"]})
    missao_limite = float(cfg.get("missao_limite", 250))
    missao_gasto = fetchone(db, f"SELECT COALESCE(SUM(saida),0) as s FROM lancamentos WHERE data LIKE {p} AND categoria IN ('iFood e Besteiras','iFood','Besteiras')", (like,))["s"] or 0
    proximas_contas = fetchall(db, f"SELECT * FROM agenda WHERE status='Pendente' ORDER BY vencimento LIMIT 6")
    metas = fetchall(db, "SELECT * FROM metas WHERE status != 'Concluída' LIMIT 3")
    hoje = date.today()
    for item in proximas_contas:
        if item.get("vencimento"):
            try:
                venc = date.fromisoformat(item["vencimento"])
                diff = (venc - hoje).days
                item["dias"] = diff
                item["status_label"] = "Pago" if item["status"]=="Pago" else "Atrasado" if diff<0 else "Próximo" if diff<=5 else "Futuro"
            except: pass
    return jsonify({"cfg": cfg, "resumo": resumo,
        "proxima_conta": proxima,
        "contas_atrasadas": {"count": len(atrasadas), "total": sum(x["valor"] or 0 for x in atrasadas)},
        "contas_proximas7": {"count": len(proximas7), "total": sum(x["valor"] or 0 for x in proximas7)},
        "total_dividas": total_dividas, "dividas": dividas,
        "por_categoria": por_cat, "gastos_extras": gastos_extras,
        "missao": {"meta": cfg.get("missao_mes",""), "limite": missao_limite, "gasto": missao_gasto},
        "proximas_contas": proximas_contas, "metas": metas})

@app.route("/api/config", methods=["GET","POST"])
def api_config():
    db = get_db()
    if request.method == "POST":
        p = "%s" if USE_POSTGRES else "?"
        for k, v in request.json.items():
            if USE_POSTGRES:
                ex(db, f"INSERT INTO config (chave,valor) VALUES ({p},{p}) ON CONFLICT (chave) DO UPDATE SET valor=EXCLUDED.valor", (k, str(v)))
            else:
                ex(db, f"INSERT OR REPLACE INTO config VALUES ({p},{p})", (k, str(v)))
        db.commit()
        return jsonify({"ok": True})
    rows = fetchall(db, "SELECT chave, valor FROM config")
    return jsonify({r["chave"]: r["valor"] for r in rows})

@app.route("/api/lancamentos")
def api_lancamentos():
    db = get_db()
    mes = request.args.get("mes", get_mes_atual())
    tipo = request.args.get("tipo", "")
    p = "%s" if USE_POSTGRES else "?"
    sql = f"SELECT * FROM lancamentos WHERE data LIKE {p}"
    params = [mes+"%"]
    if tipo: sql += f" AND tipo={p}"; params.append(tipo)
    sql += " ORDER BY data DESC, id DESC"
    return jsonify(fetchall(db, sql, params))

@app.route("/api/lancamentos", methods=["POST"])
def criar_lancamento():
    db = get_db(); d = request.json; p = "%s" if USE_POSTGRES else "?"
    ex(db, f"INSERT INTO lancamentos (data,descricao,categoria,conta,tipo,entrada,saida,observacao,criado_em) VALUES {ph(9)}",
        (d["data"],d["descricao"],d.get("categoria",""),d.get("conta","Santander"),
         d["tipo"],float(d.get("entrada",0)),float(d.get("saida",0)),d.get("observacao",""),datetime.now().isoformat()))
    db.commit(); return jsonify({"ok": True})

@app.route("/api/lancamentos/<int:lid>", methods=["PUT"])
def editar_lancamento(lid):
    db = get_db(); d = request.json; p = "%s" if USE_POSTGRES else "?"
    ex(db, f"UPDATE lancamentos SET data={p},descricao={p},categoria={p},conta={p},tipo={p},entrada={p},saida={p},observacao={p} WHERE id={p}",
        (d["data"],d["descricao"],d.get("categoria",""),d.get("conta","Santander"),
         d["tipo"],float(d.get("entrada",0)),float(d.get("saida",0)),d.get("observacao",""),lid))
    db.commit(); return jsonify({"ok": True})

@app.route("/api/lancamentos/<int:lid>", methods=["DELETE"])
def del_lancamento(lid):
    db = get_db(); p = "%s" if USE_POSTGRES else "?"
    ex(db, f"DELETE FROM lancamentos WHERE id={p}", (lid,)); db.commit(); return jsonify({"ok": True})

@app.route("/api/agenda")
def api_agenda():
    db = get_db()
    mes = request.args.get("mes", get_mes_atual())
    status_filtro = request.args.get("status", "todos")
    hoje_str = date.today().isoformat()
    p = "%s" if USE_POSTGRES else "?"
    sql = f"SELECT * FROM agenda WHERE vencimento LIKE {p}"
    params = [mes+"%"]
    if status_filtro == "pendentes": sql += " AND status='Pendente'"
    elif status_filtro == "pagas": sql += " AND status='Pago'"
    elif status_filtro == "atrasadas":
        sql += f" AND status='Pendente' AND vencimento < {p}"; params.append(hoje_str)
    sql += " ORDER BY vencimento"
    rows = fetchall(db, sql, params)
    hoje = date.today()
    for d in rows:
        if d.get("vencimento"):
            try:
                venc = date.fromisoformat(d["vencimento"]); diff = (venc-hoje).days
                d["status_label"] = "Pago" if d["status"]=="Pago" else "Atrasado" if diff<0 else "Próximo" if diff<=5 else "Futuro"
                d["dias"] = diff
            except: d["status_label"]="Futuro"; d["dias"]=999
    total_pendente = sum(r["valor"] or 0 for r in rows if r["status"]=="Pendente")
    total_pago = sum(r["valor"] or 0 for r in rows if r["status"]=="Pago")
    return jsonify({"itens": rows, "total_pendente": total_pendente, "total_pago": total_pago})

@app.route("/api/agenda", methods=["POST"])
def criar_agenda():
    db = get_db(); d = request.json
    ex(db, f"INSERT INTO agenda (descricao,tipo,categoria,vencimento,valor,status,observacao,recorrente,criado_em) VALUES {ph(9)}",
        (d["descricao"],d.get("tipo","Fixa"),d.get("categoria","Outros"),
         d.get("vencimento",""),float(d.get("valor",0)),
         d.get("status","Pendente"),d.get("observacao",""),d.get("recorrente",0),datetime.now().isoformat()))
    db.commit(); return jsonify({"ok": True})

@app.route("/api/agenda/<int:aid>", methods=["PUT"])
def editar_agenda(aid):
    db = get_db(); d = request.json; p = "%s" if USE_POSTGRES else "?"
    ex(db, f"UPDATE agenda SET descricao={p},tipo={p},categoria={p},vencimento={p},valor={p},status={p},observacao={p} WHERE id={p}",
        (d["descricao"],d.get("tipo","Fixa"),d.get("categoria","Outros"),
         d.get("vencimento",""),float(d.get("valor",0)),d.get("status","Pendente"),d.get("observacao",""),aid))
    db.commit(); return jsonify({"ok": True})

@app.route("/api/agenda/<int:aid>/pagar", methods=["POST"])
def pagar_agenda(aid):
    db = get_db(); p = "%s" if USE_POSTGRES else "?"
    ex(db, f"UPDATE agenda SET status='Pago', pago_em={p} WHERE id={p}", (date.today().isoformat(), aid))
    item = fetchone(db, f"SELECT * FROM agenda WHERE id={p}", (aid,))
    if item:
        ex(db, f"INSERT INTO lancamentos (data,descricao,categoria,conta,tipo,entrada,saida,observacao,criado_em) VALUES {ph(9)}",
            (date.today().isoformat(),item["descricao"],item["categoria"],"Santander",
             "Saída",0,item["valor"],"Pago via Agenda",datetime.now().isoformat()))
    db.commit(); return jsonify({"ok": True})

@app.route("/api/agenda/<int:aid>", methods=["DELETE"])
def del_agenda(aid):
    db = get_db(); p = "%s" if USE_POSTGRES else "?"
    ex(db, f"DELETE FROM agenda WHERE id={p}", (aid,)); db.commit(); return jsonify({"ok": True})

@app.route("/api/dividas")
def api_dividas():
    db = get_db(); p = "%s" if USE_POSTGRES else "?"
    dividas = fetchall(db, "SELECT * FROM dividas ORDER BY status DESC, oferta_atual")
    result = []
    for d in dividas:
        pags = fetchall(db, f"SELECT * FROM divida_pagamentos WHERE divida_id={p} ORDER BY data DESC", (d["id"],))
        total_pago = sum(x["valor"] or 0 for x in pags)
        result.append({**d, "pagamentos": pags, "total_pago": total_pago})
    total_orig = sum(d["valor_original"] or 0 for d in dividas if d["status"]=="Aberta")
    total_oferta = sum(d["oferta_atual"] or 0 for d in dividas if d["status"]=="Aberta")
    return jsonify({"dividas": result, "total_original": total_orig, "total_oferta": total_oferta, "economia": total_orig-total_oferta})

@app.route("/api/dividas", methods=["POST"])
def criar_divida():
    db = get_db(); d = request.json
    ex(db, f"INSERT INTO dividas (credor,tipo,valor_original,oferta_atual,status,prioridade,observacao) VALUES {ph(7)}",
        (d["credor"],d.get("tipo","CPF"),float(d.get("valor_original",0)),
         float(d.get("oferta_atual",0)),"Aberta",d.get("prioridade","Alta"),d.get("observacao","")))
    db.commit(); return jsonify({"ok": True})

@app.route("/api/dividas/<int:did>", methods=["PUT"])
def editar_divida(did):
    db = get_db(); d = request.json; p = "%s" if USE_POSTGRES else "?"
    ex(db, f"UPDATE dividas SET credor={p},tipo={p},valor_original={p},oferta_atual={p},status={p},prioridade={p},observacao={p} WHERE id={p}",
        (d["credor"],d.get("tipo","CPF"),float(d.get("valor_original",0)),
         float(d.get("oferta_atual",0)),d.get("status","Aberta"),d.get("prioridade","Alta"),d.get("observacao",""),did))
    db.commit(); return jsonify({"ok": True})

@app.route("/api/dividas/<int:did>/pagar", methods=["POST"])
def pagar_divida(did):
    db = get_db(); d = request.json; p = "%s" if USE_POSTGRES else "?"
    valor = float(d.get("valor",0))
    ex(db, f"INSERT INTO divida_pagamentos (divida_id,valor,data,observacao) VALUES {ph(4)}",
        (did,valor,date.today().isoformat(),d.get("observacao","")))
    ex(db, f"UPDATE dividas SET oferta_atual=GREATEST(0,oferta_atual-{p}) WHERE id={p}" if USE_POSTGRES else
           f"UPDATE dividas SET oferta_atual=MAX(0,oferta_atual-{p}) WHERE id={p}", (valor,did))
    div = fetchone(db, f"SELECT oferta_atual FROM dividas WHERE id={p}", (did,))
    if div and (div["oferta_atual"] or 0) <= 0:
        ex(db, f"UPDATE dividas SET status='Quitada' WHERE id={p}", (did,))
    total_pago = fetchone(db, "SELECT COALESCE(SUM(valor),0) as s FROM divida_pagamentos")["s"] or 0
    ex(db, f"UPDATE metas SET valor_atual=LEAST(valor_alvo,{p}) WHERE nome LIKE '%CPF%' OR nome LIKE '%Serasa%'" if USE_POSTGRES else
           f"UPDATE metas SET valor_atual=MIN(valor_alvo,{p}) WHERE nome LIKE '%CPF%' OR nome LIKE '%Serasa%'", (total_pago,))
    db.commit(); return jsonify({"ok": True})

@app.route("/api/dividas/<int:did>", methods=["DELETE"])
def del_divida(did):
    db = get_db(); p = "%s" if USE_POSTGRES else "?"
    ex(db, f"DELETE FROM dividas WHERE id={p}", (did,))
    ex(db, f"DELETE FROM divida_pagamentos WHERE divida_id={p}", (did,))
    db.commit(); return jsonify({"ok": True})

@app.route("/api/metas")
def api_metas():
    db = get_db(); p = "%s" if USE_POSTGRES else "?"
    total_pago = fetchone(db, "SELECT COALESCE(SUM(valor),0) as s FROM divida_pagamentos")["s"] or 0
    ex(db, f"UPDATE metas SET valor_atual=LEAST(valor_alvo,{p}) WHERE nome LIKE '%CPF%' OR nome LIKE '%Serasa%'" if USE_POSTGRES else
           f"UPDATE metas SET valor_atual=MIN(valor_alvo,{p}) WHERE nome LIKE '%CPF%' OR nome LIKE '%Serasa%'", (total_pago,))
    db.commit()
    return jsonify(fetchall(db, "SELECT * FROM metas ORDER BY id"))

@app.route("/api/metas", methods=["POST"])
def criar_meta():
    db = get_db(); d = request.json
    ex(db, f"INSERT INTO metas (nome,valor_alvo,valor_atual,prazo,status,cor,observacao) VALUES {ph(7)}",
        (d["nome"],float(d["valor_alvo"]),float(d.get("valor_atual",0)),
         d.get("prazo",""),"Em andamento",d.get("cor","#10b981"),d.get("observacao","")))
    db.commit(); return jsonify({"ok": True})

@app.route("/api/metas/<int:mid>", methods=["PUT"])
def editar_meta(mid):
    db = get_db(); d = request.json; p = "%s" if USE_POSTGRES else "?"
    ex(db, f"UPDATE metas SET nome={p},valor_alvo={p},valor_atual={p},prazo={p},status={p},cor={p},observacao={p} WHERE id={p}",
        (d["nome"],float(d["valor_alvo"]),float(d.get("valor_atual",0)),
         d.get("prazo",""),d.get("status","Em andamento"),d.get("cor","#10b981"),d.get("observacao",""),mid))
    db.commit(); return jsonify({"ok": True})

@app.route("/api/metas/<int:mid>/depositar", methods=["POST"])
def depositar_meta(mid):
    db = get_db(); d = request.json; p = "%s" if USE_POSTGRES else "?"
    ex(db, f"UPDATE metas SET valor_atual=LEAST(valor_alvo,valor_atual+{p}) WHERE id={p}" if USE_POSTGRES else
           f"UPDATE metas SET valor_atual=MIN(valor_alvo,valor_atual+{p}) WHERE id={p}", (float(d["valor"]),mid))
    m = fetchone(db, f"SELECT * FROM metas WHERE id={p}", (mid,))
    if m and (m["valor_atual"] or 0) >= (m["valor_alvo"] or 0):
        ex(db, f"UPDATE metas SET status='Concluída' WHERE id={p}", (mid,))
    db.commit(); return jsonify({"ok": True})

@app.route("/api/metas/<int:mid>", methods=["DELETE"])
def del_meta(mid):
    db = get_db(); p = "%s" if USE_POSTGRES else "?"
    ex(db, f"DELETE FROM metas WHERE id={p}", (mid,)); db.commit(); return jsonify({"ok": True})

@app.route("/api/historico")
def api_historico():
    db = get_db()
    return jsonify(fetchall(db, "SELECT * FROM historico ORDER BY mes DESC LIMIT 12"))

@app.route("/api/historico/fechar", methods=["POST"])
def fechar_mes():
    db = get_db(); p = "%s" if USE_POSTGRES else "?"
    mes = get_mes_atual(); resumo = calcular_resumo(db, mes)
    obs = request.json.get("observacao","")
    if USE_POSTGRES:
        ex(db, f"INSERT INTO historico (mes,entradas,saidas,guardado,observacao) VALUES ({p},{p},{p},{p},{p}) ON CONFLICT (mes) DO UPDATE SET entradas=EXCLUDED.entradas,saidas=EXCLUDED.saidas,guardado=EXCLUDED.guardado,observacao=EXCLUDED.observacao",
            (mes,resumo["entradas"],resumo["saidas"],resumo["guardado"],obs))
    else:
        ex(db, f"INSERT OR REPLACE INTO historico (mes,entradas,saidas,guardado,observacao) VALUES ({p},{p},{p},{p},{p})",
            (mes,resumo["entradas"],resumo["saidas"],resumo["guardado"],obs))
    db.commit(); return jsonify({"ok": True})

@app.route("/api/reset", methods=["POST"])
def reset():
    db = get_db()
    for t in ["lancamentos","agenda","divida_pagamentos"]:
        ex(db, f"DELETE FROM {t}")
    ex(db, "UPDATE metas SET valor_atual=0, status='Em andamento'")
    ex(db, "UPDATE config SET valor='0' WHERE chave='saldo_santander'")
    db.commit(); return jsonify({"ok": True})

# ─── STARTUP ─────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    print(f"Modo: {'PostgreSQL (produção)' if USE_POSTGRES else 'SQLite (local)'}")
    init_db(); print("Banco pronto!")
    port = int(os.environ.get("PORT", 5000))
    app.run(debug=not USE_POSTGRES, host="0.0.0.0", port=port)

# Inicializa para gunicorn (Railway)
with app.app_context():
    try:
        init_db()
    except Exception as e:
        print(f"Init DB: {e}")
