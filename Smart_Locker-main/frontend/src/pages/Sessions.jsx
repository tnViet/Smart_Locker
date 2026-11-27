import React,{useCallback,useEffect,useState} from 'react';
import {CalendarDays,CheckCircle2,ChevronLeft,ChevronRight,Eye,Filter,RefreshCw} from 'lucide-react';
import {api} from '../api/client';
import {useAuth} from '../context/AuthContext';
import {useToast} from '../context/ToastContext';
import {Badge,Button,EmptyState,ErrorBox,KeyValue,Loading,Modal,PageHeader,SectionHeader,Table} from '../components/UI';
import {apiError,dateTime,money,fmtDuration,label} from '../utils/format';
export default function Sessions(){
 const [page,setPage]=useState(1),[state,setState]=useState(''),[date,setDate]=useState(''),[data,setData]=useState(null),[error,setError]=useState(''),[detail,setDetail]=useState(null),[busy,setBusy]=useState(false),[payMethod,setPayMethod]=useState('');
 const {isAdmin}=useAuth(),toast=useToast();
 const load=useCallback(async()=>{try{setError('');setData(await api.sessions({...state?{state}:{},...date?{date}:{},page,page_size:10}))}catch(e){setError(apiError(e))}},[state,date,page]);
 useEffect(()=>{void load()},[load]);
 const openDetail=async id=>{setBusy(true);setPayMethod('');try{setDetail(await api.session(id))}catch(e){toast(apiError(e),'error')}finally{setBusy(false)}};
 const markPaid=async()=>{if(!window.confirm(`Xác nhận đã thu TIỀN MẶT cho phiên #${detail.id}? (Nếu khách đang chờ ở tủ, khóa tủ sẽ tự động mở ngay)`))return;setBusy(true);try{await api.markPaid(detail.id);toast('Đã xác nhận thu tiền mặt thành công!');setDetail(await api.session(detail.id));await load()}catch(e){toast(apiError(e),'error')}finally{setBusy(false)}};
 const payHost=(window.location.hostname==='localhost'||window.location.hostname==='127.0.0.1')?'192.168.1.235':window.location.hostname;
 const payUrl=detail?.pay_code?`http://${payHost}:9000/P/${detail.pay_code}`:'';
 return <><PageHeader title="Phiên gửi đồ" eyebrow="LOCKER01 / SESSIONS" description="Tra cứu thời điểm gửi/lấy đồ, chọn thanh toán Tích hợp Vé gửi xe (P2), Thanh toán trực tiếp (P1) hoặc Tiền mặt." actions={<Button icon={RefreshCw} variant="outline" onClick={load}>Làm mới</Button>}/>
 <section className="panel"><SectionHeader title="Danh sách phiên" subtitle="Bấm vào biểu tượng ở cuối dòng để xem chi tiết hoặc chọn phương thức thanh toán"/><div className="filterbar"><div className="form-field"><label htmlFor="state">Trạng thái</label><select id="state" value={state} onChange={e=>{setState(e.target.value);setPage(1)}}><option value="">Tất cả trạng thái</option>{['CREATED','OPEN','OCCUPIED','RELEASING','CLOSED','CANCELLED'].map(s=><option key={s} value={s}>{label(s)}</option>)}</select></div><div className="form-field"><label htmlFor="date">Ngày tạo phiên</label><input id="date" type="date" value={date} onChange={e=>{setDate(e.target.value);setPage(1)}}/></div><button className="btn btn-soft" onClick={()=>{setState('');setDate('');setPage(1)}}>Xóa bộ lọc</button></div>
 {error&&<ErrorBox message={error} onRetry={load}/>}{!data?<Loading/>:data.results?.length===0?<EmptyState title="Không tìm thấy phiên" description="Hãy thử thay đổi bộ lọc."/>:<Table headings={['MÃ','NGƯỜI SỬ DỤNG','NGĂN','TRẠNG THÁI','BẮT ĐẦU','THỜI LƯỢNG','PHÍ','THANH TOÁN','']}>{(data.results||[]).map(s=><tr key={s.id}><td><strong className="code">#{s.id}</strong></td><td><span className="table-main">{s.user_name||'—'}</span><span className="table-sub">{s.card_uid||'—'}</span></td><td>Ngăn {s.compartment_number||s.compartment}</td><td><Badge value={s.state}/></td><td>{dateTime(s.occupied_at||s.created_at)}</td><td>{fmtDuration(s.duration_min)}</td><td><strong>{money(s.state==='CLOSED'?s.fee:s.current_fee)}</strong></td><td><Badge value={s.payment_status}/></td><td><button className="row-action" onClick={()=>openDetail(s.id)} title={isAdmin?'Xem chi tiết & Xác nhận Tiền mặt':'Chọn phương thức thanh toán'}><Eye size={18}/></button></td></tr>)}</Table>}
 {data&&<div className="pagination"><span>Hiển thị {data.results?.length||0} / {data.count||0} phiên</span><div><button aria-label="Trang trước" disabled={page===1} onClick={()=>setPage(p=>p-1)}><ChevronLeft size={18}/></button><span>Trang {page} / {Math.max(1,Math.ceil((data.count||0)/10))}</span><button aria-label="Trang sau" disabled={page>=Math.ceil((data.count||0)/10)} onClick={()=>setPage(p=>p+1)}><ChevronRight size={18}/></button></div></div>}</section>
 {detail&&<Modal title={`Chi tiết phiên #${detail.id}`} description={isAdmin?'Quản trị viên xem thông tin phiên và xác nhận thu tiền mặt tại quầy.':'Dành cho người dùng: Chọn phương thức thanh toán tích hợp vé gửi xe hoặc thanh toán trực tiếp.'} onClose={()=>setDetail(null)} footer={<>{isAdmin&&detail.payment_status!=='PAID'&&detail.state==='OCCUPIED'&&<Button onClick={markPaid} icon={CheckCircle2} disabled={busy}>💵 Xác nhận thu Tiền mặt ({money(detail.fee??detail.current_fee)})</Button>}<Button variant="outline" onClick={()=>setDetail(null)}>Đóng</Button></>}>
  <div className="kv-grid"><KeyValue title="Người gửi" value={detail.user_name}/><KeyValue title="UID thẻ" value={detail.card_uid}/><KeyValue title="Ngăn" value={`Ngăn ${detail.compartment_number||detail.compartment}`}/><KeyValue title="Trạng thái" value={<Badge value={detail.state}/>}/><KeyValue title="Tạo phiên" value={dateTime(detail.created_at)}/><KeyValue title="Bắt đầu tính giờ" value={dateTime(detail.occupied_at)}/><KeyValue title="Kết thúc" value={dateTime(detail.closed_at)}/><KeyValue title="Phí" value={money(detail.state==='CLOSED'?detail.fee:detail.current_fee)}/><KeyValue title="Thanh toán" value={<Badge value={detail.payment_status}/>}/></div>

  {!isAdmin&&detail.payment_status!=='PAID'&&detail.state==='OCCUPIED'&&detail.pay_code&&<div style={{marginTop:18,padding:16,borderRadius:14,background:'#f8fafc',border:'1.5px solid #cbd5e1'}}>
    <div style={{fontWeight:800,fontSize:14,color:'#0f172a',marginBottom:10}}>
      📱 Chọn phương thức thanh toán sau khi quét QR:
    </div>
    <div style={{display:'grid',gridTemplateColumns:'1fr 1fr',gap:10}}>
      <button type="button" onClick={()=>setPayMethod('P2')} style={{padding:12,borderRadius:12,border:payMethod==='P2'?'2px solid #2563eb':'1px solid #cbd5e1',background:payMethod==='P2'?'#eff6ff':'#ffffff',cursor:'pointer',textAlign:'left'}}>
        <div style={{fontWeight:800,color:'#1d4ed8',fontSize:14}}>🚲 1. Thanh toán tích hợp</div>
        <div style={{fontSize:12,color:'#475569',marginTop:4}}>Tích hợp phí tủ vào vé gửi xe ({detail.card_uid?`PK-${detail.card_uid.slice(0,6)}`:'Vé xe'})</div>
      </button>
      <button type="button" onClick={()=>setPayMethod('P1')} style={{padding:12,borderRadius:12,border:payMethod==='P1'?'2px solid #059669':'1px solid #cbd5e1',background:payMethod==='P1'?'#ecfdf5':'#ffffff',cursor:'pointer',textAlign:'left'}}>
        <div style={{fontWeight:800,color:'#047857',fontSize:14}}>💳 2. Thanh toán trực tiếp</div>
        <div style={{fontSize:12,color:'#475569',marginTop:4}}>Thanh toán chuyển khoản trực tiếp cho phiên gửi đồ</div>
      </button>
    </div>

    {payMethod&&<div style={{marginTop:14,padding:14,borderRadius:12,background:payMethod==='P2'?'#dbeafe':'#d1fae5',border:payMethod==='P2'?'1.5px solid #2563eb':'1.5px solid #059669',textAlign:'center'}}>
      <div style={{fontSize:13,fontWeight:700,color:'#0f172a',marginBottom:6}}>
        {payMethod==='P2'?'🚲 Đã chọn: Thanh toán tích hợp với Vé gửi xe':'💳 Đã chọn: Thanh toán trực tiếp'}
      </div>
      <div style={{fontSize:12,color:'#334155',marginBottom:8}}>
        Truy cập đường dẫn dưới đây để thực hiện thanh toán:
      </div>
      <div style={{background:'#ffffff',padding:'10px 14px',borderRadius:10,border:'1px solid #94a3b8',fontWeight:800,fontSize:15,marginBottom:10,wordBreak:'break-all'}}>
        <a href={`/P/${detail.pay_code}?mode=${payMethod}`} target="_blank" rel="noreferrer" style={{color:payMethod==='P2'?'#1d4ed8':'#047857',textDecoration:'underline'}}>
          {payUrl}
        </a>
      </div>
      <a className="btn btn-primary" href={`/P/${detail.pay_code}?mode=${payMethod}`} target="_blank" rel="noreferrer" style={{display:'inline-flex',alignItems:'center',gap:6,textDecoration:'none'}}>
        🔗 Mở {payUrl} để thanh toán
      </a>
    </div>}
  </div>}

  <h3 className="modal-subheading">Nhật ký sự kiện</h3>{detail.events?.length?<div className="event-list">{detail.events.map(e=><div key={e.id}><span className="event-dot"/><div><strong>{e.event_type}</strong><small>{dateTime(e.device_time)} · {e.request_id}</small></div></div>)}</div>:<p className="muted">Chưa có sự kiện trong phiên này.</p>}</Modal>}
 </>;
}
