import os
import uuid
from datetime import datetime
from flask import Flask, render_template, request, redirect, url_for, send_from_directory, flash, jsonify
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, login_user, login_required, logout_user, current_user, UserMixin
from werkzeug.utils import secure_filename

app = Flask(__name__)
app.secret_key = 'supersecretkey'
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///db.sqlite3'
app.config['UPLOAD_FOLDER'] = 'static/uploads'
app.config['AVATAR_FOLDER'] = 'static/avatars'
app.config['MUSIC_FOLDER'] = 'static/music'
app.config['MAX_CONTENT_LENGTH'] = 30 * 1024 * 1024  # 30 MB

db = SQLAlchemy(app)
login_manager = LoginManager()
login_manager.login_view = "login"
login_manager.init_app(app)

class User(UserMixin, db.Model):
    id = db.Column(db.String(36), primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    password = db.Column(db.String(120), nullable=False)
    avatar = db.Column(db.String(256))
    music = db.Column(db.String(256))
    bio = db.Column(db.Text)

class Project(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120))
    version = db.Column(db.String(32))
    description = db.Column(db.Text)
    filename = db.Column(db.String(128))
    user_id = db.Column(db.String(36), db.ForeignKey('user.id'))
    uploaded_at = db.Column(db.DateTime, default=datetime.utcnow)
    category = db.Column(db.String(32), nullable=False, default='Общее')

class Vote(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.String(36), db.ForeignKey('user.id'))
    project_id = db.Column(db.Integer, db.ForeignKey('project.id'))
    value = db.Column(db.Integer)  # +1 - лайк, -1 - дизлайк

@login_manager.user_loader
def load_user(user_id):
    return User.query.get(user_id)

@app.route("/")
def index():
    cat = request.args.get("cat", "")
    search = request.args.get("q", "")
    projects_query = Project.query
    if cat:
        projects_query = projects_query.filter(Project.category == cat)
    if search:
        projects_query = projects_query.filter(
            Project.name.ilike(f"%{search}%") | Project.description.ilike(f"%{search}%")
        )
    projects = projects_query.order_by(Project.uploaded_at.desc()).all()
    author_dict = {u.id: u.username for u in User.query.all()}
    votes = Vote.query.all()
    votes_dict = {}
    for v in votes:
        votes_dict.setdefault(v.project_id, []).append(v.value)
    user_votes = {}
    if current_user.is_authenticated:
        for v in Vote.query.filter_by(user_id=current_user.id).all():
            user_votes[v.project_id] = v.value
    profiles = {u.id: u for u in User.query.all()}
    categories = sorted(set(p.category for p in Project.query.all()))
    return render_template("index.html",
                           projects=projects,
                           votes_dict=votes_dict,
                           author_dict=author_dict,
                           user_votes=user_votes,
                           profiles=profiles,
                           categories=categories,
                           selected_cat=cat,
                           search=search)

@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        if not username or not password:
            flash("Заполните все поля!")
            return render_template('register.html')
        if User.query.filter_by(username=username).first():
            flash("Имя занято!")
            return render_template('register.html')
        user = User(id=str(uuid.uuid4()), username=username, password=password)
        db.session.add(user)
        db.session.commit()
        flash("Регистрация успешна, войдите!")
        return redirect(url_for('login'))
    return render_template('register.html')

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        user = User.query.filter_by(username=request.form['username']).first()
        if user and user.password == request.form['password']:
            login_user(user)
            return redirect(url_for('index'))
        flash("Неверный логин или пароль")
    return render_template('login.html')

@app.route('/logout')
@login_required
def logout():
    logout_user()
    return redirect(url_for('index'))

@app.route('/upload', methods=["GET", "POST"])
@login_required
def upload():
    cats = ["игры", "код", "идеи", "информатика", "прогресс", "другое"]
    if request.method == "POST":
        name = request.form.get("name")
        version = request.form.get("version")
        description = request.form.get("description")
        file = request.files["file"]
        category = request.form.get("category")
        if not name or not file or not category:
            flash("Заполните все поля и выберите файл!")
            return redirect(request.url)
        uuid_fn = str(uuid.uuid4()) + "_" + secure_filename(file.filename)
        filepath = os.path.join(app.config['UPLOAD_FOLDER'], uuid_fn)
        file.save(filepath)
        project = Project(
            name=name,
            version=version,
            description=description,
            filename=uuid_fn,
            user_id=current_user.id,
            uploaded_at=datetime.utcnow(),
            category=category
        )
        db.session.add(project)
        db.session.commit()
        flash("Проект добавлен!")
        return redirect(url_for("index"))
    return render_template("upload.html", categories=cats)

@app.route("/download/<filename>")
def download(filename):
    return send_from_directory(app.config['UPLOAD_FOLDER'], filename, as_attachment=True)

@app.route("/vote/<int:project_id>/<string:vote_type>", methods=["GET"])
@login_required
def vote(project_id, vote_type):
    value = 1 if vote_type == "like" else -1
    vote = Vote.query.filter_by(user_id=current_user.id, project_id=project_id).first()
    if vote and vote.value == value:
        db.session.delete(vote)
    elif vote:
        vote.value = value
    else:
        db.session.add(Vote(user_id=current_user.id, project_id=project_id, value=value))
    db.session.commit()
    likes = Vote.query.filter_by(project_id=project_id, value=1).count()
    dislikes = Vote.query.filter_by(project_id=project_id, value=-1).count()
    return jsonify({"likes": likes, "dislikes": dislikes})

@app.route('/delete/<int:project_id>', methods=["POST"])
@login_required
def delete_project(project_id):
    project = Project.query.get_or_404(project_id)
    if project.user_id != current_user.id:
        flash("Вы не автор проекта!")
        return redirect(url_for("index"))
    try:
        path = os.path.join(app.config['UPLOAD_FOLDER'], project.filename)
        if os.path.exists(path):
            os.remove(path)
    except:
        pass
    Vote.query.filter_by(project_id=project_id).delete()
    db.session.delete(project)
    db.session.commit()
    flash("Проект удалён!")
    return redirect(url_for("index"))

@app.route('/profile', methods=['GET', 'POST'])
@login_required
def profile():
    user = current_user
    if request.method == "POST":
        bio = request.form.get("bio")
        avatar = request.files.get("avatar")
        music = request.files.get("music")
        if bio: user.bio = bio.strip()
        if avatar:
            filename = str(uuid.uuid4()) + "_" + secure_filename(avatar.filename)
            avatar.save(os.path.join(app.config['AVATAR_FOLDER'], filename))
            user.avatar = filename
        if music:
            filename = str(uuid.uuid4()) + "_" + secure_filename(music.filename)
            music.save(os.path.join(app.config['MUSIC_FOLDER'], filename))
            user.music = filename
        db.session.commit()
        flash("Профиль обновлён.")
        return redirect(url_for("profile"))
    projects = Project.query.filter_by(user_id=user.id).all()
    ids = [p.id for p in projects]
    likes = Vote.query.filter(Vote.project_id.in_(ids), Vote.value == 1).count()
    dislikes = Vote.query.filter(Vote.project_id.in_(ids), Vote.value == -1).count()
    return render_template('profile.html', user=user, likes=likes, dislikes=dislikes, projects=projects)

@app.route('/user/<string:username>')
def user_profile(username):
    user = User.query.filter_by(username=username).first_or_404()
    projects = Project.query.filter_by(user_id=user.id).all()
    ids = [p.id for p in projects]
    likes = Vote.query.filter(Vote.project_id.in_(ids), Vote.value == 1).count()
    dislikes = Vote.query.filter(Vote.project_id.in_(ids), Vote.value == -1).count()
    return render_template('user_profile.html', user=user, likes=likes, dislikes=dislikes, projects=projects)

@app.route('/avatars/<filename>')
def get_avatar(filename):
    return send_from_directory(app.config['AVATAR_FOLDER'], filename)

@app.route('/music/<filename>')
def get_music(filename):
    return send_from_directory(app.config['MUSIC_FOLDER'], filename)

@app.route('/search/users')
def search_users():
    q = request.args.get("q", "")
    results = User.query.filter(User.username.ilike(f"%{q}%")).all() if q else []
    return render_template("search_users.html", results=results, q=q)

def prepare_environment():
    with app.app_context():
        db.create_all()
        os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
        os.makedirs(app.config['AVATAR_FOLDER'], exist_ok=True)
        os.makedirs(app.config['MUSIC_FOLDER'], exist_ok=True)

if __name__ == "__main__":
    prepare_environment()
    app.run(debug=True)
