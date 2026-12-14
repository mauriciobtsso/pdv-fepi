package br.org.fepiaui.pdv;

import android.app.Activity;
import android.os.Bundle;
import android.content.Intent;
import android.content.SharedPreferences;
import android.net.Uri;
import android.graphics.Color;
import android.view.View;
import android.widget.*;

/** Native launcher for the existing secure PDV web application. No embedded database or credentials. */
public class MainActivity extends Activity {
    private EditText address;
    private SharedPreferences prefs;
    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        prefs=getSharedPreferences("pdv",MODE_PRIVATE);
        LinearLayout root=new LinearLayout(this);root.setOrientation(LinearLayout.VERTICAL);int pad=(int)(24*getResources().getDisplayMetrics().density);root.setPadding(pad,pad*2,pad,pad);root.setBackgroundColor(Color.rgb(245,245,247));
        ImageView logo=new ImageView(this);logo.setImageResource(R.drawable.pdv_icon);root.addView(logo,new LinearLayout.LayoutParams(pad*3,pad*3));
        TextView title=new TextView(this);title.setText("PDV FEPI");title.setTextSize(28);title.setTextColor(Color.rgb(40,23,107));root.addView(title);
        TextView text=new TextView(this);text.setText("Livraria Ramiro Gama\nInforme o endereço HTTPS autorizado pela FEPI. O PDV abre no navegador seguro; todos os terminais compartilham o estoque central.");text.setTextSize(16);root.addView(text);
        address=new EditText(this);address.setSingleLine(true);address.setInputType(android.text.InputType.TYPE_CLASS_TEXT|android.text.InputType.TYPE_TEXT_VARIATION_URI);address.setHint("https://endereço-do-pdv");address.setText(prefs.getString("server", ""));root.addView(address);
        Button open=new Button(this);open.setText("Abrir PDV");root.addView(open);open.setOnClickListener(v->open());
        TextView note=new TextView(this);note.setText("Conexão obrigatória para vendas móveis. Nunca ignore avisos de certificado. Versão 0.15.0.");root.addView(note);setContentView(root);
    }
    private void open(){
        try {Uri u=Uri.parse(address.getText().toString().trim());if(!"https".equals(u.getScheme())||u.getHost()==null||u.getUserInfo()!=null||u.getQuery()!=null||u.getFragment()!=null||!(u.getPath()==null||u.getPath().isEmpty()||u.getPath().equals("/")))throw new IllegalArgumentException();
            prefs.edit().putString("server",u.toString()).apply();startActivity(new Intent(Intent.ACTION_VIEW,u).addCategory(Intent.CATEGORY_BROWSABLE));
        } catch(Exception e){Toast.makeText(this,"Informe um endereço HTTPS válido e use um navegador atualizado.",Toast.LENGTH_LONG).show();}
    }
}
