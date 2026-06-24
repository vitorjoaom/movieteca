import sqlite3
import pathlib
import numpy as np
import pandas as pd
import plotly.graph_objects as go
import plotly.express as px
from plotly.subplots import make_subplots
import plotly.io as pio
from django.shortcuts import render, get_object_or_404
from django.http import JsonResponse

DB = pathlib.Path(__file__).resolve().parent.parent / "movie.sqlite"

# ── Paleta e layout ──────────────────────────────────────────────────────────
PALETTE = ["#c084fc","#f472b6","#fb923c","#facc15","#4ade80",
           "#22d3ee","#60a5fa","#a78bfa","#f87171","#34d399"]
BG      = "#0a0a0f"
CARD    = "#12121a"
CARD2   = "#1a1a26"
GRID    = "#232335"
ACCENT  = "#c084fc"
ACCENT2 = "#a78bfa"
TEXT    = "#f1f5f9"
MUTED   = "#94a3b8"

LAYOUT = dict(
    paper_bgcolor=BG, plot_bgcolor=BG,
    font=dict(color=TEXT, family="Inter, Segoe UI, Arial", size=12),
    title_font=dict(size=17, color=TEXT),
    legend=dict(bgcolor=CARD, bordercolor=GRID, borderwidth=1, font=dict(color=MUTED)),
    margin=dict(t=55, b=40, l=55, r=30),
)

def _html(fig):
    return pio.to_html(fig, full_html=False, include_plotlyjs=False,
                       config={"responsive": True, "displayModeBar": False})

def _load():
    conn = sqlite3.connect(DB)
    imdb = pd.read_sql("SELECT * FROM IMDB", conn)
    earn = pd.read_sql("SELECT * FROM earning", conn)
    genre = pd.read_sql("SELECT * FROM genre", conn)
    conn.close()

    # limpeza básica
    vote_cols = [c for c in imdb.columns if c.startswith("CVotes") or c.startswith("Votes")]
    for c in vote_cols:
        imdb[c] = pd.to_numeric(imdb[c], errors="coerce")
    imdb["MetaCritic"] = pd.to_numeric(imdb["MetaCritic"], errors="coerce")
    imdb["Budget"] = pd.to_numeric(imdb["Budget"], errors="coerce")
    imdb["Runtime_min"] = imdb["Runtime"].str.extract(r"(\d+)").astype(float)

    # extrair ano do título
    imdb["Year"] = imdb["Title"].str.extract(r"\((\d{4})\)").astype(float)
    imdb["Title_clean"] = imdb["Title"].str.replace(r"\s*\(.*\)", "", regex=True).str.strip()

    df = imdb.merge(earn, on="Movie_id", how="left")
    genre_agg = genre.groupby("Movie_id")["genre"].apply(lambda x: ", ".join(x)).reset_index()
    df = df.merge(genre_agg, on="Movie_id", how="left")
    df["ROI"] = (df["Worldwide"] - df["Budget"]) / df["Budget"] * 100
    df["Profit"] = df["Worldwide"] - df["Budget"]
    return df, genre


# ── HOME ─────────────────────────────────────────────────────────────────────
def home(request):
    df, genre = _load()

    kpis = {
        "total": len(df),
        "rating_medio": f"{df['Rating'].mean():.2f}",
        "bilheteria_total": f"$ {df['Worldwide'].sum()/1e9:.2f}B",
        "orcamento_total": f"$ {df['Budget'].sum()/1e9:.2f}B",
        "roi_medio": f"{df['ROI'].mean():.0f}%",
        "votos_total": f"{df['TotalVotes'].sum():,}",
        "runtime_medio": f"{df['Runtime_min'].mean():.0f} min",
        "generos": genre["genre"].nunique(),
    }

    # Top 10 por rating
    top10 = df.nlargest(10, "Rating")[["Title_clean","Rating","TotalVotes"]].copy()
    fig1 = go.Figure(go.Bar(
        x=top10["Rating"], y=top10["Title_clean"], orientation="h",
        marker=dict(
            color=top10["Rating"],
            colorscale=[[0, PALETTE[0]], [0.5, PALETTE[3]], [1, PALETTE[4]]],
            line=dict(color=GRID, width=0.5),
        ),
        text=[f"{r:.1f}" for r in top10["Rating"]],
        textposition="outside", textfont=dict(color=MUTED, size=11),
    ))
    fig1.update_layout(**LAYOUT, title="🏆 Top 10 Filmes por Rating IMDB",
        xaxis=dict(gridcolor=GRID, range=[7, 10]),
        yaxis=dict(gridcolor=GRID, autorange="reversed"), height=400)

    # Rating vs TotalVotes
    fig2 = go.Figure(go.Scatter(
        x=df["TotalVotes"], y=df["Rating"], mode="markers",
        text=df["Title_clean"],
        marker=dict(color=PALETTE[0], size=10, opacity=0.8,
                    line=dict(color=GRID, width=0.8)),
        hovertemplate="<b>%{text}</b><br>Votos: %{x:,}<br>Rating: %{y}<extra></extra>",
    ))
    fig2.update_layout(**LAYOUT, title="⭐ Rating × Total de Votos",
        xaxis=dict(gridcolor=GRID, title="Total de Votos", tickformat=","),
        yaxis=dict(gridcolor=GRID, title="Rating IMDB"), height=400)

    # Distribuição de ratings (histograma)
    fig3 = go.Figure(go.Histogram(
        x=df["Rating"], nbinsx=20,
        marker=dict(color=PALETTE[6], line=dict(color=GRID, width=0.5)),
        opacity=0.9,
    ))
    fig3.update_layout(**LAYOUT, title="📊 Distribuição de Ratings",
        xaxis=dict(gridcolor=GRID, title="Rating"),
        yaxis=dict(gridcolor=GRID, title="Quantidade"), height=350)

    # Bilheteria por ano
    py = df.dropna(subset=["Year","Worldwide"]).groupby("Year")["Worldwide"].sum().reset_index()
    fig4 = go.Figure(go.Bar(
        x=py["Year"], y=py["Worldwide"] / 1e6,
        marker=dict(color=PALETTE[5], line=dict(color=GRID, width=0.3)),
    ))
    fig4.update_layout(**LAYOUT, title="💰 Bilheteria Total por Ano (Worldwide, $M)",
        xaxis=dict(gridcolor=GRID, title="Ano", dtick=1),
        yaxis=dict(gridcolor=GRID, title="Bilheteria ($M)", tickformat=",.0f"),
        height=360)

    charts = [_html(f) for f in [fig1, fig2, fig3, fig4]]
    return render(request, "dashboard/home.html", {"kpis": kpis, "charts": charts})


# ── GÊNEROS ──────────────────────────────────────────────────────────────────
def genres(request):
    df, genre_df = _load()

    # Explodir filmes com múltiplos gêneros
    genre_exp = genre_df.merge(
        df[["Movie_id","Rating","Worldwide","Budget","TotalVotes","ROI"]],
        on="Movie_id", how="left"
    )

    # Contagem por gênero
    gc = genre_exp["genre"].value_counts().reset_index()
    gc.columns = ["genre","count"]
    fig1 = go.Figure(go.Bar(
        x=gc["count"], y=gc["genre"], orientation="h",
        marker=dict(color=PALETTE[:len(gc)], line=dict(color=GRID, width=0.5)),
        text=gc["count"], textposition="outside", textfont=dict(color=MUTED, size=11),
    ))
    fig1.update_layout(**LAYOUT, title="🎬 Filmes por Gênero",
        xaxis=dict(gridcolor=GRID, zeroline=False),
        yaxis=dict(gridcolor=GRID, autorange="reversed"), height=420)

    # Rating médio por gênero
    gr = genre_exp.groupby("genre")["Rating"].mean().sort_values(ascending=False).reset_index()
    fig2 = go.Figure(go.Bar(
        x=gr["Rating"], y=gr["genre"], orientation="h",
        marker=dict(
            color=gr["Rating"],
            colorscale=[[0, PALETTE[7]], [1, PALETTE[4]]],
            line=dict(color=GRID, width=0.5),
        ),
        text=[f"{r:.2f}" for r in gr["Rating"]],
        textposition="outside", textfont=dict(color=MUTED, size=11),
    ))
    fig2.update_layout(**LAYOUT, title="⭐ Rating Médio por Gênero",
        xaxis=dict(gridcolor=GRID, range=[6, 9]),
        yaxis=dict(gridcolor=GRID, autorange="reversed"), height=420)

    # Bilheteria média por gênero (donut)
    gb = genre_exp.groupby("genre")["Worldwide"].mean().sort_values(ascending=False).head(10).reset_index()
    fig3 = go.Figure(go.Pie(
        labels=gb["genre"], values=gb["Worldwide"],
        hole=0.5, marker=dict(colors=PALETTE[:10]),
        textfont=dict(color=TEXT, size=11),
        hovertemplate="<b>%{label}</b><br>Média: $%{value:,.0f}<extra></extra>",
    ))
    fig3.update_layout(**LAYOUT, title="💵 Bilheteria Média por Gênero (Top 10)", height=420)

    # ROI por gênero
    roi_g = genre_exp.groupby("genre")["ROI"].mean().sort_values(ascending=False).reset_index()
    roi_g = roi_g.dropna()
    fig4 = go.Figure(go.Bar(
        x=roi_g["ROI"], y=roi_g["genre"], orientation="h",
        marker=dict(
            color=[PALETTE[4] if v >= 0 else PALETTE[8] for v in roi_g["ROI"]],
            line=dict(color=GRID, width=0.5),
        ),
        text=[f"{v:.0f}%" for v in roi_g["ROI"]],
        textposition="outside", textfont=dict(color=MUTED, size=10),
    ))
    fig4.update_layout(**LAYOUT, title="📈 ROI Médio por Gênero (%)",
        xaxis=dict(gridcolor=GRID, title="ROI (%)"),
        yaxis=dict(gridcolor=GRID, autorange="reversed"), height=420)

    charts = [_html(f) for f in [fig1, fig2, fig3, fig4]]
    return render(request, "dashboard/genres.html", {"charts": charts})


# ── BILHETERIA & FINANCEIRO ───────────────────────────────────────────────────
def financial(request):
    df, _ = _load()
    dff = df.dropna(subset=["Budget","Worldwide"]).copy()

    # Budget vs Worldwide scatter
    fig1 = px.scatter(
        dff, x="Budget", y="Worldwide",
        size="TotalVotes", color="Rating",
        hover_name="Title_clean",
        hover_data={"Budget":":.0f","Worldwide":":.0f","Rating":True},
        color_continuous_scale=[[0,PALETTE[7]],[0.5,PALETTE[0]],[1,PALETTE[4]]],
        labels={"Budget":"Orçamento ($)","Worldwide":"Bilheteria Worldwide ($)"},
        title="🎯 Orçamento × Bilheteria Worldwide (tamanho = votos, cor = rating)",
    )
    fig1.update_layout(**LAYOUT,
        xaxis=dict(gridcolor=GRID, tickformat=",.0f", zeroline=False),
        yaxis=dict(gridcolor=GRID, tickformat=",.0f", zeroline=False),
        coloraxis_colorbar=dict(title="Rating", tickfont=dict(color=MUTED)),
        height=500)

    # Top 10 lucro
    top_profit = dff.nlargest(10, "Profit")[["Title_clean","Profit","Budget","Worldwide"]].copy()
    fig2 = go.Figure()
    fig2.add_trace(go.Bar(name="Orçamento", x=top_profit["Title_clean"],
        y=top_profit["Budget"]/1e6, marker_color=PALETTE[7]))
    fig2.add_trace(go.Bar(name="Bilheteria", x=top_profit["Title_clean"],
        y=top_profit["Worldwide"]/1e6, marker_color=PALETTE[4]))
    fig2.update_layout(**LAYOUT, barmode="group",
        title="💸 Top 10 Filmes por Lucro — Orçamento vs Bilheteria ($M)",
        xaxis=dict(gridcolor=GRID, tickangle=-25),
        yaxis=dict(gridcolor=GRID, title="Valor ($M)", tickformat=",.0f"),
        height=440)

    # Domestic vs Worldwide
    fig3 = go.Figure()
    fig3.add_trace(go.Bar(name="Doméstico", x=dff["Title_clean"],
        y=dff["Domestic"]/1e6, marker_color=PALETTE[5]))
    fig3.add_trace(go.Bar(name="Worldwide", x=dff["Title_clean"],
        y=dff["Worldwide"]/1e6, marker_color=PALETTE[0]))
    fig3.update_layout(**LAYOUT, barmode="overlay",
        title="🌍 Receita Doméstica vs Worldwide por Filme ($M)",
        xaxis=dict(gridcolor=GRID, tickangle=-40, tickfont=dict(size=8)),
        yaxis=dict(gridcolor=GRID, title="$M", tickformat=",.0f"),
        height=420)

    # ROI distribuição
    roi_clean = dff["ROI"].dropna()
    fig4 = go.Figure(go.Histogram(
        x=roi_clean, nbinsx=25,
        marker=dict(color=PALETTE[2], line=dict(color=GRID, width=0.5)), opacity=0.9,
    ))
    fig4.add_vline(x=roi_clean.mean(), line_dash="dash", line_color=PALETTE[4],
                   annotation_text=f"Média: {roi_clean.mean():.0f}%",
                   annotation_font=dict(color=PALETTE[4]))
    fig4.update_layout(**LAYOUT, title="📊 Distribuição de ROI (%)",
        xaxis=dict(gridcolor=GRID, title="ROI (%)"),
        yaxis=dict(gridcolor=GRID, title="Quantidade"), height=360)

    charts = [_html(f) for f in [fig1, fig2, fig3, fig4]]
    return render(request, "dashboard/financial.html", {"charts": charts})


# ── VOTOS & AUDIÊNCIA ─────────────────────────────────────────────────────────
def audience(request):
    df, _ = _load()

    # Votos por faixa etária (média)
    faixas = {
        "< 18": "CVotesU18", "18–29": "CVotes1829",
        "30–44": "CVotes3044", "45+": "CVotes45A",
    }
    medias = {k: df[v].mean() for k, v in faixas.items()}
    fig1 = go.Figure(go.Bar(
        x=list(medias.keys()), y=list(medias.values()),
        marker=dict(color=PALETTE[:4], line=dict(color=GRID, width=0.5)),
        text=[f"{v:,.0f}" for v in medias.values()],
        textposition="outside", textfont=dict(color=MUTED),
    ))
    fig1.update_layout(**LAYOUT, title="👥 Média de Votos por Faixa Etária",
        xaxis=dict(gridcolor=GRID), yaxis=dict(gridcolor=GRID, tickformat=","),
        height=360)

    # Votos M vs F por filme (top 15)
    top15 = df.nlargest(15, "TotalVotes")[["Title_clean","CVotesMale","CVotesFemale"]].copy()
    fig2 = go.Figure()
    fig2.add_trace(go.Bar(name="Masculino", x=top15["Title_clean"],
        y=top15["CVotesMale"], marker_color=PALETTE[5]))
    fig2.add_trace(go.Bar(name="Feminino", x=top15["Title_clean"],
        y=top15["CVotesFemale"], marker_color=PALETTE[1]))
    fig2.update_layout(**LAYOUT, barmode="group",
        title="⚥ Votos Masculinos vs Femininos — Top 15 Filmes",
        xaxis=dict(gridcolor=GRID, tickangle=-30, tickfont=dict(size=9)),
        yaxis=dict(gridcolor=GRID, tickformat=","), height=440)

    # Votos US vs não-US
    total_us  = df["CVotesUS"].sum()
    total_nus = df["CVotesnUS"].sum()
    fig3 = go.Figure(go.Pie(
        labels=["EUA","Resto do Mundo"], values=[total_us, total_nus],
        hole=0.5, marker=dict(colors=[PALETTE[5], PALETTE[0]]),
        textfont=dict(color=TEXT, size=13),
    ))
    fig3.update_layout(**LAYOUT, title="🌎 Distribuição de Votos: EUA vs Mundo", height=380)

    # Rating IMDb vs MetaCritic
    dfc = df.dropna(subset=["MetaCritic"])
    fig4 = go.Figure()
    fig4.add_trace(go.Scatter(
        x=dfc["MetaCritic"], y=dfc["Rating"], mode="markers",
        text=dfc["Title_clean"],
        marker=dict(color=PALETTE[0], size=10, opacity=0.8,
                    line=dict(color=GRID, width=0.8)),
        hovertemplate="<b>%{text}</b><br>MetaCritic: %{x}<br>IMDB: %{y}<extra></extra>",
    ))
    # linha de tendência
    z = np.polyfit(dfc["MetaCritic"], dfc["Rating"], 1)
    x_line = np.linspace(dfc["MetaCritic"].min(), dfc["MetaCritic"].max(), 100)
    fig4.add_trace(go.Scatter(
        x=x_line, y=np.poly1d(z)(x_line), mode="lines",
        line=dict(color=PALETTE[4], width=2, dash="dot"), name="Tendência",
    ))
    fig4.update_layout(**LAYOUT, title="🎭 IMDB Rating × MetaCritic Score",
        xaxis=dict(gridcolor=GRID, title="MetaCritic"),
        yaxis=dict(gridcolor=GRID, title="Rating IMDB"), height=420)

    # Votos por nota (distribuição CVotes por estrela)
    colunas_notas = [f"CVotes{i:02d}" for i in range(1, 11)]
    labels_notas  = [f"{i}★" for i in range(1, 11)]
    medias_notas  = [df[c].mean() for c in colunas_notas]
    fig5 = go.Figure(go.Bar(
        x=labels_notas, y=medias_notas,
        marker=dict(
            color=medias_notas,
            colorscale=[[0, PALETTE[8]], [0.5, PALETTE[3]], [1, PALETTE[4]]],
            line=dict(color=GRID, width=0.5),
        ),
    ))
    fig5.update_layout(**LAYOUT, title="🌟 Distribuição Média de Votos por Nota (1–10)",
        xaxis=dict(gridcolor=GRID, title="Nota"),
        yaxis=dict(gridcolor=GRID, title="Votos médios", tickformat=","),
        height=360)

    charts = [_html(f) for f in [fig1, fig2, fig3, fig4, fig5]]
    return render(request, "dashboard/audience.html", {"charts": charts})


# ── EXPLORADOR ────────────────────────────────────────────────────────────────
def explorer(request):
    df, genre_df = _load()

    genre_filter = request.GET.get("genre", "")
    sort_by = request.GET.get("sort", "Rating")

    genre_agg = genre_df.groupby("Movie_id")["genre"].apply(lambda x: ", ".join(x)).reset_index()
    dfe = df.merge(genre_agg, on="Movie_id", how="left")

    all_genres = sorted(genre_df["genre"].unique().tolist())

    if genre_filter:
        ids = genre_df[genre_df["genre"] == genre_filter]["Movie_id"].tolist()
        dfe = dfe[dfe["Movie_id"].isin(ids)]

    sort_cols = {"Rating": False, "Worldwide": False, "Budget": False,
                 "TotalVotes": False, "ROI": False, "Runtime_min": False}
    if sort_by not in sort_cols:
        sort_by = "Rating"
    dfe = dfe.sort_values(sort_by, ascending=sort_cols[sort_by])

    filmes = dfe[["Title_clean","Year","Rating","TotalVotes","Budget","Worldwide",
                  "ROI","Runtime_min","genre_y","MetaCritic"]].fillna("—").to_dict("records")

    ctx = {
        "filmes": filmes, "total": len(filmes),
        "all_genres": all_genres,
        "sel_genre": genre_filter, "sort_by": sort_by,
    }
    return render(request, "dashboard/explorer.html", ctx)
